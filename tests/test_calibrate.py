import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import numpy as np

from support import requires

from harmonic_analysis import calibrate

ROOT = Path(__file__).resolve().parents[1]
PLAYER = Path(os.environ.get("HARMONIC_PLAYER", ROOT / "build" / "harmonic-player")).resolve()
FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def event_times(seconds):
    times, index = [], 0
    while calibrate.FIRST_SECONDS + index * calibrate.PERIOD_SECONDS < seconds:
        times.append(calibrate.FIRST_SECONDS + index * calibrate.PERIOD_SECONDS)
        index += 1
    return np.array(times)


def filmed_luma(frame_starts, frame_seconds, picture_delay, dark=16.0, white=235.0):
    """Mean luma of frames that integrate the delayed flashes over their whole exposure."""
    onsets = event_times(frame_starts[-1] + 1) + picture_delay
    luma = []
    for start in frame_starts:
        lit = sum(max(0.0, min(start + frame_seconds, onset + calibrate.FLASH_SECONDS) - max(start, onset))
                  for onset in onsets)
        luma.append(dark + (white - dark) * lit / frame_seconds)
    return np.array(luma)


def recorded_audio(seconds, sound_delay, noise=0.002, seed=3):
    rate = calibrate.AUDIO_RATE
    rng = np.random.default_rng(seed)
    samples = noise * rng.standard_normal(int(seconds * rate))
    click = int(calibrate.CLICK_SECONDS * rate)
    tone = 0.3 * np.sin(2 * np.pi * calibrate.CLICK_HZ * np.arange(click) / rate)
    for onset in event_times(seconds) + sound_delay:
        start = int(round(onset * rate))
        if start + click <= len(samples):
            samples[start:start + click] += tone
    return samples


class PatternTests(unittest.TestCase):
    def test_constants_match_the_player(self):
        header = (ROOT / "native" / "include" / "harmonic.hpp").read_text()

        def constant(name):
            match = re.search(rf"inline constexpr double calibration_{name} = ([^;]+);", header)
            self.assertIsNotNone(match, name)
            return float(eval(match.group(1), {}))  # literals such as 8.0 / 7.0

        self.assertAlmostEqual(constant("first_seconds"), calibrate.FIRST_SECONDS)
        self.assertAlmostEqual(constant("period_seconds"), calibrate.PERIOD_SECONDS)
        self.assertAlmostEqual(constant("flash_seconds"), calibrate.FLASH_SECONDS)
        self.assertAlmostEqual(constant("click_seconds"), calibrate.CLICK_SECONDS)
        self.assertAlmostEqual(constant("click_hz"), calibrate.CLICK_HZ)
        self.assertIn(f"max_offset_seconds = {calibrate.MAX_OFFSET_MS / 1000:.1f};", header)


class MeasureTests(unittest.TestCase):
    """Synthetic films: frames integrate the flash over their exposure, clicks sit in noise."""

    def film(self, picture_ms, sound_ms, fps=30.0, seconds=20.0, jitter=0.0):
        frame = 1 / fps
        starts = np.arange(0, seconds, frame)
        if jitter:
            starts = starts + np.random.default_rng(5).uniform(-jitter, jitter, len(starts))
        luma = filmed_luma(starts, frame, picture_ms / 1000)
        # The 50% crossing of an exposure-integrated step falls at the frame centre.
        return starts + frame / 2, luma, recorded_audio(seconds, sound_ms / 1000)

    def test_recovers_the_lag_and_the_offset_to_save(self):
        for fps in (30.0, 60.0, 29.97):
            with self.subTest(fps=fps):
                times, luma, samples = self.film(picture_ms=35, sound_ms=82, fps=fps)
                result = calibrate.measure(times, luma, samples, 0.0, applied_ms=10)
                self.assertGreaterEqual(result["events"], 15)
                self.assertAlmostEqual(result["lag_ms"]["median"], 47, delta=1.5)
                self.assertAlmostEqual(result["suggested_offset_ms"], 10 - result["lag_ms"]["median"], places=1)
                self.assertTrue(result["in_range"])

    def test_sound_before_picture_gives_a_positive_offset(self):
        times, luma, samples = self.film(picture_ms=60, sound_ms=5)
        result = calibrate.measure(times, luma, samples, 0.0)
        self.assertAlmostEqual(result["lag_ms"]["median"], -55, delta=1.5)
        self.assertGreater(result["suggested_offset_ms"], 50)

    def test_audio_start_time_shifts_the_clicks(self):
        times, luma, samples = self.film(picture_ms=0, sound_ms=0)
        result = calibrate.measure(times, luma, samples, 0.25)
        self.assertAlmostEqual(result["lag_ms"]["median"], 250, delta=1.5)

    def test_frame_time_jitter_stays_in_the_spread(self):
        times, luma, samples = self.film(picture_ms=20, sound_ms=40, jitter=0.002)
        result = calibrate.measure(times, luma, samples, 0.0)
        self.assertAlmostEqual(result["lag_ms"]["median"], 20, delta=2.5)

    def test_without_flashes_or_clicks_it_refuses(self):
        times, luma, samples = self.film(picture_ms=0, sound_ms=0)
        with self.assertRaisesRegex(calibrate.CalibrationError, "no flashes"):
            calibrate.measure(times, np.full_like(luma, 100.0), samples, 0.0)
        quiet = 0.002 * np.random.default_rng(1).standard_normal(len(samples))
        with self.assertRaisesRegex(calibrate.CalibrationError, "pairs found"):
            calibrate.measure(times, luma, quiet, 0.0)

    def test_summary_names_the_direction(self):
        times, luma, samples = self.film(picture_ms=0, sound_ms=30)
        lines = calibrate.summary(calibrate.measure(times, luma, samples, 0.0))
        self.assertIn("after the picture", lines[1])
        self.assertIn("save -30", lines[2])


@requires(FFMPEG, "FFmpeg is needed to decode calibration films")
class FilmTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write_film(self, picture_ms, sound_ms, seconds=10.0, fps=30):
        width, height = 64, 36
        frame = 1 / fps
        starts = np.arange(int(seconds * fps)) * frame
        luma = filmed_luma(starts, frame, picture_ms / 1000)
        frames = np.repeat(np.clip(np.round(luma), 0, 255).astype(np.uint8), width * height)
        samples = (np.clip(recorded_audio(seconds, sound_ms / 1000), -1, 1) * 32767).astype("<i2")
        raw_video, raw_audio = self.root / "frames.gray", self.root / "audio.s16"
        raw_video.write_bytes(frames.tobytes())
        raw_audio.write_bytes(samples.tobytes())
        film = self.root / "film.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{width}x{height}",
                        "-r", str(fps), "-i", str(raw_video), "-f", "s16le", "-ar", str(calibrate.AUDIO_RATE),
                        "-ac", "1", "-i", str(raw_audio), "-c:v", "ffv1", "-c:a", "pcm_s16le", str(film)],
                       check=True, timeout=60)
        return film

    def test_a_film_gives_the_lag(self):
        film = self.write_film(picture_ms=30, sound_ms=70)
        result = calibrate.analyze(film, applied_ms=0)
        self.assertGreaterEqual(result["events"], 7)
        # Frame times are frame starts, half a frame before the exposure's centre.
        self.assertAlmostEqual(result["lag_ms"]["median"], 40 + 1000 / 60, delta=2)
        self.assertAlmostEqual(result["video"]["frame_ms"], 1000 / 30, delta=0.1)

    def test_run_prints_the_command_and_json(self):
        film = self.write_film(picture_ms=0, sound_ms=50)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = calibrate.run(argparse.Namespace(video=film, applied_ms=20.0, json=False))
        self.assertEqual(status, 0)
        self.assertIn("harmonic player --calibrate --offset-ms", output.getvalue())
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            calibrate.run(argparse.Namespace(video=film, applied_ms=20.0, json=True))
        document = json.loads(output.getvalue())
        self.assertEqual(document["kind"], "harmonic.calibration-measurement.v1")
        self.assertEqual(document["applied_offset_ms"], 20.0)
        self.assertEqual(len(document["pairs"]), document["events"])

    def test_missing_file_and_silent_film_fail_cleanly(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(calibrate.run(argparse.Namespace(video=self.root / "none.mp4", applied_ms=0.0,
                                                              json=False)), 1)
            self.assertEqual(calibrate.run(argparse.Namespace(video=self.root / "none.mp4", applied_ms=5000.0,
                                                              json=False)), 2)
        self.assertIn("no such file", errors.getvalue())
        self.assertIn("--applied-ms", errors.getvalue())


@requires(PLAYER.is_file(), "Build the native player to run integration checks")
class PlayerCalibrateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.config = Path(self.temporary.name) / "config"

    def invoke(self, *arguments):
        environment = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_AUDIO_DRIVER="dummy",
                           SDL_VIDEODRIVER="offscreen", SDL_VIDEO_DRIVER="offscreen",
                           XDG_CONFIG_HOME=str(self.config))
        return subprocess.run([str(PLAYER), "--calibrate", *arguments], text=True, capture_output=True,
                              env=environment, timeout=20)

    def test_pattern_plays_and_exits(self):
        result = self.invoke("--exit-after", "0.5")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Calibrating", result.stdout)
        self.assertFalse(self.config.exists())

    def test_save_offset_needs_no_bundle(self):
        result = self.invoke("--offset-ms", "37.5", "--save-offset")
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads((self.config / "harmonic" / "calibration.json").read_text())
        self.assertEqual([entry["offset_ms"] for entry in saved["devices"].values()], [37.5])

    def test_other_options_are_refused(self):
        for arguments, message in ((("bundle",), "takes no bundle"), (("--start", "3"), "takes no bundle"),
                                   (("--save-offset",), "needs --offset-ms"),
                                   (("--offset-ms", "2500"), "+/-2000")):
            with self.subTest(arguments=arguments):
                result = self.invoke(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
        self.assertFalse(self.config.exists())
