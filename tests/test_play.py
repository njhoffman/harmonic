import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from harmonic_analysis import play
from harmonic_analysis.command import main


class PlayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.tracks = [self.track("a", "Michael Jackson", "Billie Jean", "Billie Jean.mp3"),
                       self.track("b", "Someone Else", "Jean Genie Cover", "genie.flac"),
                       self.track("c", "", "", "untagged field recording.wav")]
        patcher = patch.object(play, "list_tracks", side_effect=lambda database: self.tracks)
        patcher.start()
        self.addCleanup(patcher.stop)

    def track(self, key: str, artist: str, title: str, file: str, *, bundles: int = 1) -> dict:
        audio = self.root / file
        audio.write_bytes(b"audio")
        manifests = []
        for index in range(bundles):
            manifest = self.root / f"{key}-bundle-{index}" / "manifest.json"
            manifest.parent.mkdir()
            manifest.write_text("{}")
            manifests.append({"manifest_path": str(manifest), "cache_key": "harmonic.mix.v1", "manifest_sha256": ""})
        tags = {key: value for key, value in (("ARTIST", artist), ("title", title)) if value}
        return {"source_sha256": key * 64, "pcm_sha256": "", "sample_count": 48000 * 125, "tags": tags,
                "locations": [{"path": str(self.root / "gone.mp3"), "last_seen": ""},
                              {"path": str(audio), "last_seen": ""}],
                "bundles": manifests}

    def run_play(self, *words) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["play", *words])
        return status, out.getvalue(), err.getvalue()

    def test_every_word_must_match_tags_or_file_names(self):
        self.assertEqual([t["source_sha256"][0] for t in play.matches(self.tracks, ["JEAN"])], ["a", "b"])
        self.assertEqual([t["source_sha256"][0] for t in play.matches(self.tracks, ["billie", "jackson"])], ["a"])
        self.assertEqual([t["source_sha256"][0] for t in play.matches(self.tracks, ["field"])], ["c"])
        self.assertEqual(len(play.matches(self.tracks, [])), 3)
        self.assertEqual(play.matches(self.tracks, ["billie", "genie"]), [])

    def test_dry_run_prints_the_player_command_with_existing_paths(self):
        self.tracks[0] = self.track("d", "Michael Jackson", "Billie Jean", "Billie Jean 2.mp3", bundles=2)
        status, out, _ = self.run_play("billie", "-n", "--", "--start=30", "--fullscreen")
        self.assertEqual(status, 0)
        self.assertEqual(out.strip(), " ".join([
            "harmonic player", str(self.root / "d-bundle-1" / "manifest.json"),
            "--audio", f"'{self.root / 'Billie Jean 2.mp3'}'", "--start 30 --fullscreen"]))

    def test_query_words_after_the_separator_are_not_matched(self):
        status, out, _ = self.run_play("field", "--dry-run", "--", "billie")
        self.assertEqual(status, 0)
        self.assertTrue(out.rstrip().endswith(" billie"))

    def test_several_matches_are_listed_off_a_terminal(self):
        with patch.object(play, "interactive", return_value=False):
            status, _, err = self.run_play("jean")
        self.assertEqual(status, 2)
        self.assertIn("2 recordings match", err)
        self.assertIn("Michael Jackson - Billie Jean  (2:05)  aaaaaaaaaaaa", err)

    def test_several_matches_open_fzf_on_a_terminal(self):
        picked = subprocess.CompletedProcess([], 0, stdout="1\tJean Genie\n")
        with patch.object(play, "interactive", return_value=True), \
                patch.object(play.subprocess, "run", return_value=picked) as fzf:
            status, out, _ = self.run_play("jean", "-n")
        self.assertEqual(status, 0)
        self.assertIn("b-bundle-0", out)
        self.assertIn("0\tMichael Jackson - Billie Jean", fzf.call_args.kwargs["input"])
        cancelled = subprocess.CompletedProcess([], 130, stdout="")
        with patch.object(play, "interactive", return_value=True), \
                patch.object(play.subprocess, "run", return_value=cancelled):
            self.assertEqual(self.run_play("jean")[0], 130)

    def test_marked_recordings_play_in_list_order(self):
        picked = subprocess.CompletedProcess([], 0, stdout="1\tJean Genie\n0\tBillie Jean\n")
        with patch.object(play, "interactive", return_value=True), \
                patch.object(play.subprocess, "run", return_value=picked) as fzf:
            status, out, _ = self.run_play("jean", "-n")
        self.assertEqual(status, 0)
        self.assertIn("--multi", fzf.call_args.args[0])
        self.assertLess(out.index("a-bundle-0"), out.index("b-bundle-0"))
        self.assertEqual(out.count("--audio"), 2)

    def test_all_plays_every_match_and_skips_missing_files(self):
        with patch.object(play, "interactive", return_value=False):
            status, out, _ = self.run_play("--all", "-n")
        self.assertEqual(status, 0)
        self.assertEqual([word for word in out.split() if word.endswith("manifest.json")],
                         [str(self.root / f"{key}-bundle-0" / "manifest.json") for key in "abc"])
        (self.root / "genie.flac").unlink()
        status, out, err = self.run_play("-a", "jean", "-n")
        self.assertEqual(status, 0)
        self.assertIn("Skipping Someone Else - Jean Genie Cover", err)
        self.assertEqual(out.count("--audio"), 1)
        (self.root / "Billie Jean.mp3").unlink()
        status, _, err = self.run_play("-a", "jean", "-n")
        self.assertEqual(status, 1)
        self.assertIn("none of the matching recordings", err)

    def test_the_player_audio_switch_is_refused(self):
        status, _, err = self.run_play("field", "--", "--audio", "x.mp3")
        self.assertEqual(status, 1)
        self.assertIn("--audio itself", err)

    def test_missing_files_and_no_match_are_errors(self):
        status, _, err = self.run_play("nothing")
        self.assertEqual(status, 1)
        self.assertIn("no recording", err)
        Path(self.tracks[0]["bundles"][0]["manifest_path"]).unlink()
        status, _, err = self.run_play("billie")
        self.assertEqual(status, 1)
        self.assertIn("none of its bundles exist", err)
        (self.root / "genie.flac").unlink()
        status, _, err = self.run_play("genie")
        self.assertEqual(status, 1)
        self.assertIn("audio is missing at every known path", err)

    def test_plays_through_the_player(self):
        with patch("harmonic_analysis.command.run_player", return_value=0) as player:
            status, _, err = self.run_play("field", "--", "--view=graphs")
        self.assertEqual(status, 0)
        self.assertIn("untagged field recording.wav", err)
        bundle, flag, audio, *rest = player.call_args.args[0]
        self.assertEqual((flag, rest), ("--audio", ["--view", "graphs"]))
        self.assertTrue(bundle.endswith("c-bundle-0/manifest.json"))
        self.assertTrue(audio.endswith("untagged field recording.wav"))


class CatalogErrorTests(unittest.TestCase):
    def test_a_missing_catalog_is_an_error_not_a_traceback(self):
        with tempfile.TemporaryDirectory() as root:
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                status = main(["play", "x", f"--database={os.path.join(root, 'none.sqlite3')}"])
        self.assertEqual(status, 1)
        self.assertIn("harmonic play:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
