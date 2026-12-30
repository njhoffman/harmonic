import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from support import requires
import wave

import numpy as np

from harmonic_analysis.analysis import analyze, sha256_file
from harmonic_analysis import lyrics as lyrics_module

PLAYER = Path(os.environ.get("HARMONIC_PLAYER", "build/harmonic-player")).resolve()


@requires(PLAYER.is_file() and shutil.which("ffmpeg"), "Build the native player to run integration checks")
class NativeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.audio = self.root / "source with spaces.wav"
        rate = 44100
        tone = (12000 * np.sin(2 * np.pi * 440 * np.arange(2 * rate) / rate)).astype("<i2")
        with wave.open(str(self.audio), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(tone.tobytes())
        with contextlib.redirect_stdout(io.StringIO()):
            self.manifest_path = analyze(self.audio, self.root / "bundle")

    def invoke(self, *arguments, interactive=False, config=None):
        # Never read or write the owner's saved offsets or lyrics.
        environment = dict(os.environ, SDL_AUDIODRIVER="dummy",
                           XDG_CONFIG_HOME=str(config or self.root / "config"),
                           HARMONIC_LYRICS_DIR=str(self.root / "lyrics"))
        if interactive:
            environment["SDL_VIDEODRIVER"] = "offscreen"
        return subprocess.run([str(PLAYER), str(self.manifest_path), *arguments],
                              text=True, capture_output=True, env=environment, timeout=20)

    def test_native_decoder_matches_resampled_analysis_and_transport(self):
        inspect = self.invoke("--inspect")
        self.assertEqual(inspect.returncode, 0, inspect.stderr)
        self.assertIn("decoded PCM checksums match", inspect.stdout)
        playback = self.invoke("--audio-check")
        self.assertEqual(playback.returncode, 0, playback.stderr)
        self.assertIn("Audio clock check passed", playback.stdout)

    def test_changed_recording_and_corrupt_features_are_rejected(self):
        manifest = json.loads(self.manifest_path.read_text())
        manifest["source"]["sha256"] = "0" * 64
        self.manifest_path.write_text(json.dumps(manifest))
        result = self.invoke("--inspect")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("audio checksum mismatch", result.stderr)
        manifest["source"]["sha256"] = sha256_file(self.audio)
        self.manifest_path.write_text(json.dumps(manifest))
        with (self.manifest_path.parent / "mix.arrow").open("ab") as handle:
            handle.write(b"corruption")
        result = self.invoke("--inspect")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("feature checksum mismatch", result.stderr)

    def test_inconsistent_timebase_is_rejected(self):
        manifest = json.loads(self.manifest_path.read_text())
        manifest["analysis"]["hop_size"] = 1
        self.manifest_path.write_text(json.dumps(manifest))
        result = self.invoke("--inspect")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("frame count does not match", result.stderr)

    def test_frame_report_records_frames_and_scripted_seeks(self):
        report_path = self.root / "frames.json"
        result = self.invoke("--size", "960x720", "--exit-after", "0.8", "--seek-every", "0.3",
                             "--frame-report", str(report_path), interactive=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(report_path.read_text())
        self.assertEqual(report["kind"], "harmonic.frame-report.v1")
        self.assertEqual(report["view"], "graphs")
        self.assertIsNone(report["preset"])
        self.assertEqual(report["display"]["pixel_width"], 960)
        self.assertEqual(report["audio"]["sample_rate"], 48000)
        count = report["frame_count"]
        self.assertGreater(count, 2)
        frames = report["frames"]
        for column in ("begin_ns", "draw_ns", "swap_ns", "gpu_ns", "position", "queued_frames"):
            self.assertEqual(len(frames[column]), count, column)
        for begin, drawn, swapped in zip(frames["begin_ns"], frames["draw_ns"], frames["swap_ns"]):
            self.assertLessEqual(begin, drawn)
            self.assertLessEqual(drawn, swapped)
        self.assertEqual(frames["swap_ns"], sorted(frames["swap_ns"]))
        # The start-up seek plus two scripted seeks at 0.3 s and 0.6 s.
        seeks = report["seeks"]
        self.assertEqual(len(seeks), 3)
        self.assertEqual(seeks[0]["frame"], 0)
        for seek in seeks:
            self.assertGreaterEqual(seek["call_ns"], 0)
            self.assertGreaterEqual(seek["to"], 0)
        self.assertFalse(report_path.with_name("frames.json.tmp").exists())
        self.assertEqual(report["offset"], {"initial_ms": 0.0, "final_ms": 0.0, "source": "default"})
        self.assertTrue(report["audio"]["device"].startswith("dummy/"))

    def frame_offset(self, *arguments):
        report_path = self.root / "offset-frames.json"
        result = self.invoke(*arguments, "--exit-after", "0.2", "--frame-report", str(report_path),
                             interactive=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result, json.loads(report_path.read_text())["offset"]

    def test_saved_device_offset_is_applied_and_overridden(self):
        saved = self.invoke("--offset-ms", "-20", "--save-offset")
        self.assertEqual(saved.returncode, 0, saved.stderr)
        calibration_path = self.root / "config" / "harmonic" / "calibration.json"
        calibration = json.loads(calibration_path.read_text())
        self.assertEqual(calibration["kind"], "harmonic.calibration.v1")
        (device, entry), = calibration["devices"].items()
        self.assertTrue(device.startswith("dummy/"))
        self.assertEqual(entry["offset_ms"], -20.0)
        self.assertRegex(entry["saved"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        result, offset = self.frame_offset()
        self.assertIn("Applying saved offset -20 ms", result.stdout)
        self.assertEqual(offset, {"initial_ms": -20.0, "final_ms": -20.0, "source": "device"})
        _, offset = self.frame_offset("--offset-ms", "15")
        self.assertEqual(offset["source"], "argument")
        self.assertEqual(offset["initial_ms"], 15.0)
        # Saving another value keeps one entry per device and replaces it.
        self.assertEqual(self.invoke("--offset-ms", "-30.04", "--save-offset").returncode, 0)
        calibration = json.loads(calibration_path.read_text())
        self.assertEqual(list(calibration["devices"]), [device])
        self.assertEqual(calibration["devices"][device]["offset_ms"], -30.0)
        self.assertFalse(calibration_path.with_name("calibration.json.tmp").exists())

    def test_other_devices_are_preserved_and_bad_files_are_never_applied_or_overwritten(self):
        calibration_path = self.root / "config" / "harmonic" / "calibration.json"
        calibration_path.parent.mkdir(parents=True)
        other = {"offset_ms": 12.5, "saved": "2026-01-01T00:00:00Z", "player_version": "0.1.0"}
        calibration_path.write_text(json.dumps({"kind": "harmonic.calibration.v1",
                                                "devices": {"pulseaudio/HDMI": other}}))
        self.assertEqual(self.invoke("--offset-ms", "-10", "--save-offset").returncode, 0)
        devices = json.loads(calibration_path.read_text())["devices"]
        self.assertEqual(devices["pulseaudio/HDMI"], other)
        self.assertEqual(len(devices), 2)
        for content, message in (("{bad", "unreadable JSON"),
                                 (json.dumps({"kind": "other", "devices": {}}), "expected kind"),
                                 (json.dumps({"kind": "harmonic.calibration.v1",
                                              "devices": {"x": {"offset_ms": 2500}}}), "within +/-2000")):
            with self.subTest(message=message):
                calibration_path.write_text(content)
                result, offset = self.frame_offset()
                self.assertIn("Ignoring", result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual(offset["source"], "default")
                refused = self.invoke("--offset-ms", "5", "--save-offset")
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("Refusing to overwrite", refused.stderr)
                self.assertEqual(calibration_path.read_text(), content)

    def test_offset_options_are_validated(self):
        cases = [
            (("--offset-ms", "2000.5"), "within +/-2000"),
            (("--save-offset",), "needs --offset-ms"),
            (("--offset-ms", "5", "--save-offset", "--inspect"), "needs --offset-ms"),
        ]
        for arguments, message in cases:
            with self.subTest(arguments=arguments):
                result = self.invoke(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
        self.assertFalse((self.root / "config").exists())

    def test_frame_report_options_are_validated(self):
        report = str(self.root / "frames.json")
        cases = [
            (("--frame-report", report), "requires --exit-after"),
            (("--exit-after", "1", "--seek-every", "1"), "requires --frame-report"),
            (("--frame-report", report, "--exit-after", "1", "--seek-every", "-1"), "nonnegative"),
            (("--size", "1920"), "WxH"),
            (("--size", "100x720"), "320..7680"),
            (("--size", "1920x1080x2"), "WxH"),
            (("--size", "+920x720"), "WxH"),
            (("--fullscreen", "--inspect"), "interactive playback only"),
            (("--frame-report", report, "--exit-after", "1", "--audio-check"), "interactive playback only"),
        ]
        for arguments, message in cases:
            with self.subTest(arguments=arguments):
                result = self.invoke(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
        self.assertFalse(Path(report).exists())

    def lyrics_document(self) -> dict:
        manifest = json.loads(self.manifest_path.read_text())
        lrc = self.root / "tone.lrc"
        lrc.write_text("[00:00.50]First line\n[00:01.00]Caf\u00e9 second\n")
        return lyrics_module.build(lrc, manifest["source"]["sha256"], manifest["audio"]["sample_count"])

    def write_lyrics(self, document: dict, path: Path | None = None) -> Path:
        path = path or self.root / "lyrics" / f"{document['recording']['source_sha256']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document))
        return path

    def test_lyrics_file_is_validated_like_the_python_reader(self):
        document = self.lyrics_document()
        path = self.write_lyrics(document, self.root / "explicit.json")
        result = self.invoke("--inspect", "--lyrics", str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Lyrics: 2 lines, offset 0 ms", result.stdout)
        recording = document["recording"]
        line = document["lines"][0]
        invalid = {
            "kind": {**document, "kind": "harmonic.lyrics.v0"},
            "recording": {**document, "recording": {**recording, "source_sha256": "c" * 64}},
            "sample count": {**document, "recording": {**recording, "sample_count": recording["sample_count"] + 1}},
            "order": {**document, "lines": list(reversed(document["lines"]))},
            "past the end": {**document, "lines": [{**line, "end_sample": recording["sample_count"] + 1}]},
            "empty text": {**document, "lines": [{**line, "text": ""}]},
            "offset range": {**document, "correction": {"offset_ms": 30001, "set": None}},
        }
        for name, value in invalid.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    lyrics_module.validate(value, recording["source_sha256"], recording["sample_count"])
                self.write_lyrics(value, path)
                result = self.invoke("--inspect", "--lyrics", str(path))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Lyrics", result.stderr)

    def test_check_modes_read_only_explicit_lyrics(self):
        broken = self.lyrics_document()
        broken["kind"] = "broken"
        self.write_lyrics(broken)
        result = self.invoke("--inspect")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Lyrics", result.stdout + result.stderr)
        options = self.invoke("--inspect", "--lyrics", "x.json", "--no-lyrics")
        self.assertNotEqual(options.returncode, 0)
        self.assertIn("--lyrics or --no-lyrics", options.stderr)

    def test_render_check_draws_the_current_line(self):
        path = self.write_lyrics(self.lyrics_document(), self.root / "explicit.json")
        frames = {}
        for name, extra in (("plain", ()), ("lyrics", ("--lyrics", str(path)))):
            output = self.root / f"{name}.ppm"
            result = self.invoke("--render-check", str(output), "--start", "1.2", *extra)
            self.assertEqual(result.returncode, 0, result.stderr)
            frames[name] = output.read_bytes()
        self.assertNotEqual(frames["plain"], frames["lyrics"])

    def render_lyrics(self, text: str, name: str, **environment) -> tuple[bytes, str]:
        document = self.lyrics_document()
        document["lines"][0]["text"] = text
        path = self.write_lyrics(document, self.root / f"{name}.json")
        output = self.root / f"{name}.ppm"
        result = subprocess.run([str(PLAYER), str(self.manifest_path), "--render-check", str(output),
                                 "--start", "0.7", "--lyrics", str(path)], text=True, capture_output=True,
                                timeout=20, env=dict(os.environ, SDL_AUDIODRIVER="dummy",
                                                     XDG_CONFIG_HOME=str(self.root / "config"), **environment))
        self.assertEqual(result.returncode, 0, result.stderr)
        return output.read_bytes(), result.stdout + result.stderr

    @unittest.skipUnless(shutil.which("fc-match") and subprocess.run(
        ["fc-match", "-f", "%{file}", "sans-serif"], capture_output=True, text=True).stdout,
        "fontconfig has no sans-serif font")
    def test_unicode_lyrics_use_a_font_not_question_marks(self):
        accented, output = self.render_lyrics("Caf\u00e9", "accented")
        self.assertIn("Text font: ", output)
        self.assertNotEqual(accented, self.render_lyrics("Caf?", "question")[0])
        self.assertNotEqual(accented, self.render_lyrics("Cafe", "plain")[0])
        # Lowercase is drawn as lowercase now, not folded to the pixel font's capitals.
        self.assertNotEqual(self.render_lyrics("cafe", "lower")[0], self.render_lyrics("CAFE", "upper")[0])
        # A lone surrogate becomes invalid UTF-8 in the player; it draws as a replacement character.
        self.assertTrue(self.render_lyrics("Caf\udcff \u65e5\u672c", "invalid")[0].startswith(b"P6"))

    def test_without_fonts_the_pixel_font_draws_the_text(self):
        config = self.root / "fonts.conf"
        config.write_text('<?xml version="1.0"?><fontconfig><cachedir>' + str(self.root / "fc-cache") +
                          "</cachedir></fontconfig>")
        frame, output = self.render_lyrics("Caf\u00e9 \udcff", "fallback", FONTCONFIG_FILE=str(config))
        self.assertIn("Unicode text unavailable", output)
        self.assertNotIn("Text font: ", output)
        self.assertTrue(frame.startswith(b"P6"))

    def second_bundle(self) -> Path:
        audio = self.root / "second tone.wav"
        rate = 48000
        tone = (9000 * np.sin(2 * np.pi * 660 * np.arange(rate) / rate)).astype("<i2")
        with wave.open(str(audio), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(tone.tobytes())
        with contextlib.redirect_stdout(io.StringIO()):
            return analyze(audio, self.root / "second bundle")

    def test_a_list_plays_in_turn_and_skips_what_does_not_load(self):
        second = self.second_bundle()
        missing = self.root / "missing bundle"
        result = self.invoke(str(missing), str(second), "--exit-after", "3.5", interactive=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Skipping {missing}", result.stderr)
        self.assertIn("Playing 1 / 3: source with spaces.wav", result.stdout)
        # The 2 s first recording ends and the list moves past the missing one to the third.
        self.assertIn("Playing 3 / 3: second tone.wav", result.stdout)

    def test_list_options_are_validated(self):
        second = str(self.second_bundle())
        for arguments, message in ((("--inspect", second), "play only interactively"),
                                   ((second, "--audio", str(self.audio), "--audio", str(self.audio)), "once"),
                                   ((second, "--lyrics", "x.json"), "play only interactively")):
            with self.subTest(arguments):
                result = self.invoke(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
        audio_first = subprocess.run([str(PLAYER), "--audio", str(self.audio), str(self.manifest_path)],
                                     text=True, capture_output=True, timeout=20)
        self.assertIn("follows the bundle", audio_first.stderr)
        none = self.invoke(str(self.root / "missing"), "--exit-after", "0.2", interactive=True)
        self.assertEqual(none.returncode, 0, none.stderr)
        broken = subprocess.run([str(PLAYER), str(self.root / "a"), str(self.root / "b")], text=True,
                                capture_output=True, timeout=20, env=dict(os.environ, SDL_AUDIODRIVER="dummy"))
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn("None of the bundles could be played", broken.stderr)

    def inspect_json(self, *arguments) -> dict:
        result = self.invoke("--inspect", *arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(next(line for line in result.stdout.splitlines() if line.startswith("{")))

    def test_scene_controls_are_bounded_and_fall_back_to_mix_features(self):
        names = {"energy", "pulse", "bass", "voice", "brightness", "intensity"}
        for start in ("0", "0.5", "1.0", "1.99"):
            with self.subTest(start=start):
                data = self.inspect_json("--start", start)
                self.assertEqual(set(data["controls"]), names)
                for name, value in data["controls"].items():
                    self.assertGreaterEqual(value, 0, name)
                    self.assertLessEqual(value, 1, name)
                # A mix-only bundle has no vocal stream: voice is unknown, held at 0.
                self.assertEqual(data["controls"]["voice"], 0)
                self.assertIn(data["palette"], {"ember", "tide", "dusk", "moss", "slate"})
                self.assertEqual(data["palette"], data["suggested_palette"])

    def test_palette_choice_is_validated_and_overrides_the_suggestion(self):
        suggested = self.inspect_json()["suggested_palette"]
        other = "ember" if suggested != "ember" else "tide"
        data = self.inspect_json("--palette", other)
        self.assertEqual((data["palette"], data["suggested_palette"]), (other, suggested))
        result = self.invoke("--inspect", "--palette", "neon")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown palette neon", result.stderr)

    def test_controls_view_renders_without_a_preset(self):
        frames = {}
        for view in ("graphs", "controls"):
            output = self.root / f"{view}.ppm"
            result = self.invoke("--render-check", str(output), "--view", view, "--start", "1")
            self.assertEqual(result.returncode, 0, result.stderr)
            frames[view] = output.read_bytes()
        self.assertNotEqual(frames["graphs"], frames["controls"])
        for palette in ("ember", "tide"):
            output = self.root / f"{palette}.ppm"
            self.assertEqual(self.invoke("--render-check", str(output), "--palette", palette).returncode, 0)
        self.assertNotEqual((self.root / "ember.ppm").read_bytes(), (self.root / "tide.ppm").read_bytes())

    def test_playback_finds_its_lyrics_and_survives_broken_ones(self):
        report = str(self.root / "frames.json")
        path = self.write_lyrics(self.lyrics_document())
        result = self.invoke("--exit-after", "0.2", "--frame-report", report, interactive=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Lyrics: 2 lines, offset 0 ms ({path})", result.stdout)
        skipped = self.invoke("--exit-after", "0.2", "--frame-report", report, "--no-lyrics", interactive=True)
        self.assertNotIn("Lyrics", skipped.stdout)
        path.write_text("{not json")
        broken = self.invoke("--exit-after", "0.2", "--frame-report", report, interactive=True)
        self.assertEqual(broken.returncode, 0, broken.stderr)
        self.assertIn("Playing without lyrics", broken.stderr)


if __name__ == "__main__":
    unittest.main()
