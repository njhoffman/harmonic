import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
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


if __name__ == "__main__":
    unittest.main()
