import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from harmonic_analysis import lyrics
from harmonic_analysis.command import main

SOURCE = "a" * 64
RATE = lyrics.SAMPLE_RATE
SAMPLES = 60 * RATE  # a one-minute recording


def document(**changes) -> dict:
    """A valid lyrics document; changes replace top-level fields."""
    base = {"kind": lyrics.KIND,
            "recording": {"source_sha256": SOURCE, "sample_count": SAMPLES, "sample_rate": RATE},
            "source": {"format": "lrc", "path": "/x.lrc", "sha256": "b" * 64, "tags": {}, "offset_ms": 0,
                       "word_timing": False, "untimed_lines": 0, "imported": "2026-12-29T00:00:00Z",
                       "harmonic_version": "0"},
            "lines": [{"start_sample": RATE, "end_sample": 2 * RATE, "text": "one"},
                      {"start_sample": 2 * RATE, "end_sample": SAMPLES, "text": "two"}],
            "correction": {"offset_ms": 0, "set": None}, "warnings": []}
    return {**base, **changes}


# Documents both readers (lyrics.validate and the native player) must refuse.
INVALID = {
    "kind": document(kind="harmonic.lyrics.v0"),
    "recording": document(recording={"source_sha256": "c" * 64, "sample_count": SAMPLES, "sample_rate": RATE}),
    "sample count": document(recording={"source_sha256": SOURCE, "sample_count": SAMPLES + 1, "sample_rate": RATE}),
    "rate": document(recording={"source_sha256": SOURCE, "sample_count": SAMPLES, "sample_rate": 44100}),
    "order": document(lines=[{"start_sample": 2 * RATE, "end_sample": 3 * RATE, "text": "b"},
                             {"start_sample": RATE, "end_sample": 2 * RATE, "text": "a"}]),
    "empty span": document(lines=[{"start_sample": RATE, "end_sample": RATE, "text": "a"}]),
    "past the end": document(lines=[{"start_sample": RATE, "end_sample": SAMPLES + 1, "text": "a"}]),
    "empty text": document(lines=[{"start_sample": RATE, "end_sample": 2 * RATE, "text": ""}]),
    "fractional time": document(lines=[{"start_sample": 1.5, "end_sample": 2 * RATE, "text": "a"}]),
    "offset range": document(correction={"offset_ms": 30001, "set": None}),
    "offset type": document(correction={"offset_ms": "5", "set": None}),
    "no lines": {key: value for key, value in document().items() if key != "lines"},
}


class TemporaryStore(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = self.root / "store"
        patcher = patch.dict(os.environ, {"HARMONIC_LYRICS_DIR": str(self.store)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def lrc(self, text: str, name: str = "song.lrc", encoding: str = "utf-8") -> Path:
        path = self.root / name
        path.write_bytes(text.encode(encoding))
        return path


class ParseTests(unittest.TestCase):
    def test_timestamps_tags_and_word_timing(self):
        parsed = lyrics.parse_lrc("[ar:Someone]\n[TI: Song ]\n[00:01.5][00:30.25]Chorus  line\n"
                                  "[00:02.123]A <00:02.50>word line\n[00:03]\nnot timed\n\n")
        self.assertEqual(parsed["tags"], {"ar": "Someone", "ti": "Song"})
        self.assertEqual(parsed["entries"], [(1500, "Chorus line"), (30250, "Chorus line"),
                                             (2123, "A word line"), (3000, "")])
        self.assertTrue(parsed["word_timing"])
        self.assertEqual(parsed["untimed_lines"], 1)
        self.assertEqual(parsed["offset_ms"], 0)

    def test_offset_tag_and_bad_values(self):
        self.assertEqual(lyrics.parse_lrc("[offset:-250]\n[00:01.00]a")["offset_ms"], -250)
        with self.assertRaisesRegex(ValueError, "whole number"):
            lyrics.parse_lrc("[offset:soon]\n[00:01.00]a")
        with self.assertRaisesRegex(ValueError, "Seconds out of range"):
            lyrics.parse_lrc("[00:61.00]a")


class BuildTests(TemporaryStore):
    def test_lines_are_sorted_and_end_at_the_next_timestamp(self):
        built = lyrics.build(self.lrc("[00:05.00]third\n[00:01.00][00:03.00]first and second\n[00:04.00]\n"),
                             SOURCE, SAMPLES)
        self.assertEqual([(line["start_sample"], line["end_sample"], line["text"]) for line in built["lines"]],
                         [(RATE, 3 * RATE, "first and second"), (3 * RATE, 4 * RATE, "first and second"),
                          (5 * RATE, SAMPLES, "third")])
        self.assertEqual(built["correction"], {"offset_ms": 0, "set": None})
        self.assertEqual(built["recording"], {"source_sha256": SOURCE, "sample_count": SAMPLES, "sample_rate": RATE})
        self.assertEqual(lyrics.validate(built, SOURCE), built)

    def test_lines_at_the_same_time_share_its_span(self):
        built = lyrics.build(self.lrc("[00:01.00]line\n[00:01.00]translation\n[00:02.00]next"), SOURCE, SAMPLES)
        self.assertEqual([line["end_sample"] for line in built["lines"]], [2 * RATE, 2 * RATE, SAMPLES])

    def test_offset_tag_moves_lines_sooner_and_clamps_at_zero(self):
        built = lyrics.build(self.lrc("[offset:+1500]\n[00:01.00]early\n[00:10.00]later"), SOURCE, SAMPLES)
        self.assertEqual([line["start_sample"] for line in built["lines"]], [0, int(8.5 * RATE)])
        self.assertEqual(built["source"]["offset_ms"], 1500)
        self.assertIn("before 0:00", built["warnings"][0])

    def test_refuses_lyrics_that_do_not_fit_the_recording(self):
        with self.assertRaisesRegex(ValueError, "past the end of the recording"):
            lyrics.build(self.lrc("[00:30.00]a\n[01:00.00]at the very end"), SOURCE, SAMPLES)
        with self.assertRaisesRegex(ValueError, "no timed lines"):
            lyrics.build(self.lrc("[ar:x]\nplain words\n[00:01.00]\n"), SOURCE, SAMPLES)
        with self.assertRaisesRegex(ValueError, "not UTF-8"):
            lyrics.build(self.lrc("[00:01.00]Café", encoding="latin-1"), SOURCE, SAMPLES)

    def test_length_tag_and_byte_order_mark(self):
        built = lyrics.build(self.lrc("﻿[length:01:00]\n[00:01.00]fits"), SOURCE, SAMPLES)
        self.assertEqual(built["warnings"], [])
        self.assertEqual(built["lines"][0]["text"], "fits")
        built = lyrics.build(self.lrc("[length:3:30]\n[00:01.00]another edit"), SOURCE, SAMPLES)
        self.assertIn("another edit", built["warnings"][0])

    def test_unicode_text_is_kept(self):
        built = lyrics.build(self.lrc("[00:01.00]Café über 歌"), SOURCE, SAMPLES)
        self.assertEqual(built["lines"][0]["text"], "Café über 歌")


class StoreTests(TemporaryStore):
    def test_directory_precedence(self):
        with patch.dict(os.environ, {"HARMONIC_LYRICS_DIR": "", "XDG_DATA_HOME": "/data", "HOME": "/home/x"}):
            self.assertEqual(lyrics.lyrics_dir(), Path("/data/harmonic/lyrics"))
        with patch.dict(os.environ, {"HARMONIC_LYRICS_DIR": "", "XDG_DATA_HOME": "relative", "HOME": "/home/x"}):
            self.assertEqual(lyrics.lyrics_dir(), Path("/home/x/.local/share/harmonic/lyrics"))
        self.assertEqual(lyrics.lyrics_path(SOURCE), self.store / f"{SOURCE}.json")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            lyrics.lyrics_path("../../etc/passwd")

    def test_import_refuses_to_overwrite_and_replace_drops_the_correction(self):
        first = lyrics.import_lrc(self.lrc("[00:01.00]a"), SOURCE, SAMPLES)
        self.assertEqual((first["status"], first["lines"]), ("imported", 1))
        lyrics.set_offset(Path(first["path"]), -250)
        with self.assertRaisesRegex(ValueError, "--replace"):
            lyrics.import_lrc(self.lrc("[00:02.00]b"), SOURCE, SAMPLES)
        replaced = lyrics.import_lrc(self.lrc("[00:02.00]b"), SOURCE, SAMPLES, replace=True)
        self.assertEqual((replaced["status"], replaced["dropped_offset_ms"]), ("replaced", -250))
        saved = lyrics.load(Path(replaced["path"]), SOURCE)
        self.assertEqual(saved["correction"]["offset_ms"], 0)
        self.assertEqual(saved["lines"][0]["text"], "b")

    def test_offset_is_the_only_field_that_changes(self):
        path = Path(lyrics.import_lrc(self.lrc("[00:01.00]a"), SOURCE, SAMPLES)["path"])
        before = json.loads(path.read_text())
        lyrics.set_offset(path, 123.45)
        after = json.loads(path.read_text())
        self.assertEqual(after["correction"]["offset_ms"], 123.5)
        self.assertIsNotNone(after["correction"]["set"])
        self.assertEqual({key: value for key, value in after.items() if key != "correction"},
                         {key: value for key, value in before.items() if key != "correction"})
        with self.assertRaisesRegex(ValueError, "within"):
            lyrics.set_offset(path, 30001)
        self.assertFalse(path.with_name(path.name + ".tmp").exists())

    def test_validate_refuses_each_invalid_document(self):
        for name, value in INVALID.items():
            with self.subTest(name), self.assertRaises(ValueError):
                lyrics.validate(value, SOURCE, SAMPLES)

    def test_sidecar(self):
        audio = self.root / "Track.mp3"
        audio.write_bytes(b"not decoded")
        self.assertIsNone(lyrics.import_sidecar(audio, SOURCE, SAMPLES))
        self.lrc("[00:01.00]a", "Track.lrc")
        self.assertEqual(lyrics.import_sidecar(audio, SOURCE, SAMPLES)["status"], "imported")
        self.assertEqual(lyrics.import_sidecar(audio, SOURCE, SAMPLES)["status"], "kept")
        self.lrc("[00:01.00]changed", "Track.lrc")
        skipped = lyrics.import_sidecar(audio, SOURCE, SAMPLES)
        self.assertEqual(skipped["status"], "skipped")
        self.assertIn("--replace", skipped["message"])
        other = self.root / "Other.mp3"
        self.lrc("[09:00.00]too late", "Other.lrc")
        failed = lyrics.import_sidecar(other, "d" * 64, SAMPLES)
        self.assertEqual(failed["status"], "error")
        self.assertIn("past the end", failed["message"])


class CommandTests(TemporaryStore):
    def setUp(self):
        super().setUp()
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        (self.bundle / "manifest.json").write_text(json.dumps(
            {"source": {"sha256": SOURCE}, "audio": {"sample_count": SAMPLES}}))

    def run_command(self, *words) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["lyrics", *map(str, words)])
        return status, out.getvalue(), err.getvalue()

    def test_import_show_and_offset(self):
        lrc = self.lrc("[ar:Someone]\n[ti:Song]\n[00:01.00]first\n[01:00.00]too late")
        status, _, err = self.run_command("import", self.bundle, lrc)
        self.assertEqual(status, 1)
        self.assertIn("past the end", err)
        lrc = self.lrc("[ar:Someone]\n[ti:Song]\n[00:01.00]first\n[00:20.50]second")
        status, out, _ = self.run_command("import", self.bundle, lrc)
        self.assertEqual(status, 0)
        self.assertIn("Imported 2 lines", out)
        status, out, _ = self.run_command("offset", self.bundle / "manifest.json", "-250")
        self.assertEqual((status, "-250 ms" in out), (0, True))
        status, out, _ = self.run_command("show", self.bundle)
        self.assertEqual(status, 0)
        self.assertIn("Someone - Song · 2 lines · offset -250 ms", out)
        self.assertIn("0:20.50  second", out)
        status, out, _ = self.run_command("show", self.bundle, "--json")
        self.assertEqual(json.loads(out)["correction"]["offset_ms"], -250)

    def test_missing_lyrics_and_recordings(self):
        status, _, err = self.run_command("show", self.bundle)
        self.assertEqual(status, 1)
        self.assertIn("No lyrics", err)
        status, _, err = self.run_command("show", self.root / "missing.mp3")
        self.assertEqual(status, 1)
        self.assertIn("No such recording", err)

    def test_audio_file_is_found_by_its_hash(self):
        audio = self.root / "audio.mp3"
        audio.write_bytes(b"bytes")
        source, samples = lyrics.recording(audio, need_samples=False)
        self.assertEqual((len(source), samples), (64, None))
        self.assertEqual(lyrics.recording(self.bundle, need_samples=True), (SOURCE, SAMPLES))


class FakeLrclib(BaseHTTPRequestHandler):
    """Answers /api/get from the class's `answer` (status, headers, body) and records each request."""
    answer = (200, {}, b"{}")
    requests: list = []

    def do_GET(self):
        type(self).requests.append({"path": self.path, "agent": self.headers.get("User-Agent")})
        status, headers, body = type(self).answer
        self.send_response(status)
        for key, value in {"Content-Type": "application/json", **headers}.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


SYNCED = "[00:01.00] first line\n[00:20.50] second line\n[00:30.00]"


class FetchTests(CommandTests):
    def setUp(self):
        super().setUp()
        (self.bundle / "manifest.json").write_text(json.dumps(
            {"source": {"sha256": SOURCE, "path": "/music/Some Artist - Some Song.flac", "tags": {}},
             "audio": {"sample_count": SAMPLES}}))
        FakeLrclib.requests = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLrclib)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        patcher = patch.dict(os.environ, {"HARMONIC_LRCLIB_URL": f"http://127.0.0.1:{self.server.server_address[1]}"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def answer(self, status=200, body=None, headers=None):
        record = {"id": 42, "trackName": "Some Song", "artistName": "Some Artist", "albumName": "Album",
                  "duration": 60.0, "instrumental": False, "plainLyrics": "first line", "syncedLyrics": SYNCED}
        FakeLrclib.answer = (status, headers or {}, body if body is not None else json.dumps(record).encode())

    def test_fetch_imports_synced_lyrics_from_the_file_name(self):
        self.answer()
        status, out, err = self.run_command("fetch", self.bundle)
        self.assertEqual(status, 0, err)
        self.assertIn("Imported 2 lines from LRCLIB (Some Artist - Some Song)", out)
        [request] = FakeLrclib.requests
        self.assertEqual(request["path"], "/api/get?artist_name=Some+Artist&track_name=Some+Song&duration=60")
        self.assertRegex(request["agent"], r"^harmonic/\d+\.\d+\.\d+$")  # nothing that names the owner
        document = lyrics.load(lyrics.lyrics_path(SOURCE), SOURCE, SAMPLES)
        self.assertEqual([line["text"] for line in document["lines"]], ["first line", "second line"])
        self.assertEqual(document["lines"][1]["end_sample"], 30 * RATE)  # the empty timestamp ends it
        self.assertEqual((document["source"]["provider"], document["source"]["id"]), ("lrclib", 42))
        self.assertEqual(document["source"]["tags"]["ti"], "Some Song")
        self.assertEqual(document["warnings"], [])
        status, out, _ = self.run_command("show", self.bundle)
        self.assertIn("Some Artist - Some Song · 2 lines", out)

    def test_duration_just_under_a_minute_is_carried(self):
        body = {"id": 1, "duration": 59.997, "syncedLyrics": SYNCED}
        self.answer(body=json.dumps(body).encode())
        status, _, err = self.run_command("fetch", self.bundle)
        self.assertEqual(status, 0, err)
        document = lyrics.load(lyrics.lyrics_path(SOURCE), SOURCE, SAMPLES)
        self.assertEqual(document["source"]["tags"]["length"], "1:00.00")

    def test_answer_cut_off_is_an_error_message(self):
        self.answer(headers={"Content-Length": "9999"}, body=b"{}")
        status, _, err = self.run_command("fetch", self.bundle)
        self.assertEqual(status, 1)
        self.assertIn("Cannot reach LRCLIB", err)

    def test_switches_and_tags_name_the_recording(self):
        self.answer()
        (self.bundle / "manifest.json").write_text(json.dumps(
            {"source": {"sha256": SOURCE, "path": "/x/track01.flac",
                        "tags": {"ARTIST": "Tag Artist", "TITLE": "Tag Title", "album": "Tag Album"}},
             "audio": {"sample_count": SAMPLES}}))
        status, out, _ = self.run_command("fetch", self.bundle, "-n")
        self.assertEqual(status, 0)
        self.assertIn("artist_name=Tag+Artist&track_name=Tag+Title&album_name=Tag+Album&duration=60", out)
        self.assertEqual(FakeLrclib.requests, [])  # a dry run sends nothing
        status, out, _ = self.run_command("fetch", self.bundle, "--title=Other", "--album=B", "--json", "-n")
        self.assertEqual(json.loads(out)["title"], "Other")
        self.assertIn("album_name=B&", json.loads(out)["url"])

    def test_without_names_it_asks_for_them(self):
        (self.bundle / "manifest.json").write_text(json.dumps(
            {"source": {"sha256": SOURCE, "path": "/x/track01.flac", "tags": {}}, "audio": {"sample_count": SAMPLES}}))
        status, _, err = self.run_command("fetch", self.bundle)
        self.assertEqual(status, 1)
        self.assertIn("pass --artist and --title", err)
        self.assertEqual(FakeLrclib.requests, [])

    def test_existing_lyrics_are_kept_without_asking_the_network(self):
        self.answer()
        self.assertEqual(self.run_command("fetch", self.bundle)[0], 0)
        lyrics.set_offset(lyrics.lyrics_path(SOURCE), 120)
        status, _, err = self.run_command("fetch", self.bundle)
        self.assertEqual(status, 1)
        self.assertIn("--replace to fetch over it", err)
        self.assertEqual(len(FakeLrclib.requests), 1)
        status, out, _ = self.run_command("fetch", self.bundle, "--replace")
        self.assertEqual(status, 0)
        self.assertIn("Dropped the previous correction of +120 ms", out)

    def test_answers_without_usable_lyrics(self):
        cases = [((404, json.dumps({"name": "TrackNotFound"}).encode()), "no lyrics for this artist"),
                 ((429, b"{}", {"Retry-After": "7"}), "429 Too Many Requests; retry after 7 s"),
                 ((200, json.dumps({"instrumental": True, "syncedLyrics": None}).encode()), "instrumental"),
                 ((200, json.dumps({"instrumental": False, "plainLyrics": "a", "syncedLyrics": None}).encode()),
                  "only untimed lyrics"),
                 ((200, b"<html>"), "other than JSON"),
                 ((200, json.dumps({"syncedLyrics": "[01:30.00] too late"}).encode()), "past the end")]
        for answer, message in cases:
            with self.subTest(message=message):
                self.answer(*answer[:2], *(answer[2:] or ()))
                status, _, err = self.run_command("fetch", self.bundle)
                self.assertEqual(status, 1)
                self.assertIn(message, err)
                self.assertFalse(lyrics.lyrics_path(SOURCE).exists())

    def test_unreachable_server(self):
        with patch.dict(os.environ, {"HARMONIC_LRCLIB_URL": "http://127.0.0.1:9"}):
            status, _, err = self.run_command("fetch", self.bundle)
        self.assertEqual(status, 1)
        self.assertIn("Cannot reach LRCLIB", err)


if __name__ == "__main__":
    unittest.main()
