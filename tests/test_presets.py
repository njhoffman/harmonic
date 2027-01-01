import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from harmonic_analysis import presets
from harmonic_analysis.command import preset_warning

from test_projectm import CHECKER, PRESET, AudioBundleFixture

ENVIRONMENT = {"gl_renderer": "Test GPU", "width": 1920, "height": 1080, "projectm_revision": "abc"}

# A stand-in for harmonic-projectm-check --batch: its cost is read from the preset's name
# (cost-12.5.milk), crash.milk ends the process, hang.milk never answers.
FAKE_CHECKER = textwrap.dedent('''\
    import hashlib, json, re, sys, time
    log = sys.argv[sys.argv.index("--log") + 1]
    print(json.dumps({"kind": "harmonic.preset-gpu-batch.v1", "gl_renderer": "Test GPU", "width": 1920,
                      "height": 1080, "projectm_revision": "abc", "harmonic_version": "0", "start_seconds": 60}),
          flush=True)
    for line in sys.stdin:
        path = line.strip()
        open(log, "a").write(path + "\\n")
        if path.endswith("crash.milk"):
            print("segfault", file=sys.stderr, flush=True)
            sys.exit(139)
        if path.endswith("hang.milk"):
            time.sleep(30)
        match = re.search(r"cost-([0-9.]+)", path)
        value = float(match.group(1)) if match else 1.0
        print(json.dumps({"preset": path, "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
                          "status": "ok", "frames": 120, "measured_frames": 90,
                          "gpu_ms": {"p50": value, "p95": value}, "cpu_ms": {"p50": 0.5, "p95": 0.6}}), flush=True)
''')


def record(sha, gpu=None, cpu=0.5, status="ok", measured="2026-12-30T00:00:00", **changes):
    base = {"kind": presets.KIND, "measure_version": presets.MEASURE_VERSION, **ENVIRONMENT, "sha256": sha,
            "preset": f"/p/{sha}.milk", "status": status, "measured": measured,
            "gpu_ms": {"p95": gpu} if gpu is not None else {}, "cpu_ms": {"p95": cpu}}
    base.update(changes)
    base["tier"] = presets.tier(base)
    return base


class TierTests(unittest.TestCase):
    def test_cost_is_the_slower_of_gpu_and_cpu(self):
        self.assertEqual(presets.cost(record("a", gpu=3, cpu=9)), 9)
        self.assertEqual(presets.cost(record("a", gpu=10, cpu=1)), 10)
        self.assertIsNone(presets.cost(record("a", status="crashed")))

    def test_tier_edges(self):
        for gpu, expected in ((0.5, "fits"), (8.0, "fits"), (8.01, "heavy"), (14.0, "heavy"), (14.01, "over")):
            with self.subTest(gpu=gpu):
                self.assertEqual(presets.tier(record("a", gpu=gpu, cpu=0)), expected)
        for status in ("load-failed", "render-failed", "crashed", "hung"):
            self.assertEqual(presets.tier(record("a", gpu=1, status=status)), "failed")
        # A dark last frame is a fade-in as often as a broken preset: tiered by its cost.
        self.assertEqual(presets.tier(record("a", gpu=1, status="blank")), "fits")
        self.assertEqual(presets.tier(record("a", gpu=1, blank=True)), "fits")


class CacheTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.cache = Path(temporary.name) / "preset-gpu.jsonl"

    def test_latest_record_wins_and_broken_lines_are_skipped(self):
        lines = [json.dumps(record("a", gpu=3, measured="2026-12-30T01:00:00")), '{"kind": "harmonic.pres',
                 json.dumps(record("a", gpu=12, measured="2026-12-30T02:00:00")),
                 json.dumps(record("b", gpu=2, gl_renderer="Other GPU", measured="2026-12-30T03:00:00")),
                 json.dumps(record("c", gpu=2, width=1280, height=720)),
                 json.dumps({**record("d", gpu=2), "measure_version": 0})]
        self.cache.write_text("\n".join(lines) + "\n")
        records = presets.load_cache(self.cache)
        self.assertEqual(len(records), 3)  # a (twice, one key), b and c; d's measure version is old
        latest = presets.latest_by_preset(records)
        self.assertEqual(sorted(latest), ["a", "b"])
        self.assertEqual(latest["a"]["tier"], "heavy")

    def test_tiers_are_recomputed_on_load(self):
        self.cache.write_text(json.dumps({**record("a", gpu=2, status="blank"), "tier": "failed"}) + "\n")
        self.assertEqual(presets.load_cache(self.cache)[presets.key("a", ENVIRONMENT)]["tier"], "fits")


class BudgetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.library = self.root / "presets"
        (self.library / "sub").mkdir(parents=True)
        for name in ("cost-2.milk", "cost-9.milk", "sub/cost-20.milk", "sub/crash.milk", "sub/hang.milk",
                     "sub/cost-1.MILK"):
            (self.library / name).write_text(f"[preset00]\n// {name}\n")
        (self.library / "notes.txt").write_text("not a preset")
        self.log = self.root / "requests.log"
        fake = self.root / "fake-check"
        fake.write_text(f"#!/bin/sh\nexec {sys.executable} {self.root / 'fake.py'} \"$@\" --log {self.log}\n")
        fake.chmod(0o755)
        (self.root / "fake.py").write_text(FAKE_CHECKER)
        self.cache = self.root / "cache.jsonl"
        for name, value in (("HARMONIC_PROJECTM_CHECK", str(fake)),):
            patcher = patch.dict(os.environ, {name: value})
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(presets, "PRESET_TIMEOUT_SECONDS", 3)
        patcher.start()
        self.addCleanup(patcher.stop)

    def budget(self, roots=None, **options):
        messages = []
        with contextlib.redirect_stderr(io.StringIO()):
            summary = presets.budget(roots or [self.library], bundle=self.root, textures=[], cache=self.cache,
                                     log=messages.append, **options)
        return summary, messages

    def requested(self):
        return [Path(line).name for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_measures_all_records_failures_and_resumes(self):
        summary, messages = self.budget()
        self.assertEqual(summary["tiers"], {"fits": 2, "heavy": 1, "over": 1, "failed": 2})
        self.assertEqual((summary["measured"], summary["remaining"], summary["interrupted"]), (6, 0, False))
        self.assertIn("6 to go", messages[0])
        statuses = {Path(item["preset"]).name: item["status"] for item in
                    presets.latest_by_preset(presets.load_cache(self.cache)).values()}
        self.assertEqual(statuses["crash.milk"], "crashed")
        self.assertEqual(statuses["hang.milk"], "hung")
        self.assertEqual(statuses["cost-1.MILK"], "ok")  # the checker restarted after each failure
        first = len(self.requested())
        summary, messages = self.budget()
        self.assertEqual((summary["measured"], len(self.requested())), (0, first))
        self.assertIn("6 already measured", messages[0])

    def test_a_changed_preset_is_measured_again(self):
        self.budget([self.library / "cost-2.milk"])
        (self.library / "cost-2.milk").write_text("[preset00]\n// edited\n")
        summary, _ = self.budget([self.library / "cost-2.milk"])
        self.assertEqual(summary["measured"], 1)

    def test_copies_are_measured_once(self):
        (self.library / "sub/copy.milk").write_text((self.library / "cost-2.milk").read_text())
        roots = [self.library / "cost-2.milk", self.library / "sub/copy.milk"]
        summary, messages = self.budget(roots)
        self.assertEqual((summary["measured"], summary["remaining"], len(self.requested())), (1, 0, 1))
        self.assertIn("2 presets (1 copies of others), 0 already measured", messages[0])
        self.assertEqual(len(presets.listing(roots, {"fits"}, self.cache)), 2)  # both still have a tier

    def test_a_record_cut_off_by_a_kill_does_not_swallow_the_next(self):
        self.cache.write_text('{"kind": "harmonic.pres')
        self.budget([self.library / "cost-2.milk"])
        self.assertEqual(len(presets.load_cache(self.cache)), 1)

    def test_sample_is_fixed_by_its_seed(self):
        self.budget(sample=2, seed=5)
        chosen = sorted(self.requested())
        self.assertEqual(len(chosen), 2)
        summary, _ = self.budget(sample=2, seed=5)
        self.assertEqual(summary["measured"], 0)
        self.budget(sample=6, seed=5)
        self.assertEqual(len(self.requested()), 6)  # the rest of the library, the sample's two not again

    def test_interrupt_keeps_what_was_measured(self):
        original = presets.Checker.measure
        calls = []

        def stop_on_third(checker, preset):
            calls.append(preset)
            if len(calls) == 3:
                raise KeyboardInterrupt
            return original(checker, preset)

        with patch.object(presets.Checker, "measure", stop_on_third):
            summary, _ = self.budget()
        self.assertEqual((summary["interrupted"], summary["measured"], summary["remaining"]), (True, 2, 4))
        summary, _ = self.budget()
        self.assertEqual(summary["measured"], 4)

    def test_list_and_player_warning(self):
        self.budget()
        with patch.object(presets, "cache_path", return_value=self.cache):
            rows = presets.listing([self.library], {"fits", "heavy"})
            self.assertEqual([Path(row["preset"]).name for row in rows], ["cost-1.MILK", "cost-2.milk", "cost-9.milk"])
            self.assertEqual(len(presets.listing([], {"failed"})), 2)
            self.assertIsNone(preset_warning(["b", "--preset", str(self.library / "cost-2.milk")]))
            self.assertIn("heavy", preset_warning(["b", "--preset", str(self.library / "cost-9.milk")]))
            self.assertIn("over", preset_warning(["b", "--preset", str(self.library / "sub/cost-20.milk")]))
            self.assertIn("crashed", preset_warning(["b", "--preset", str(self.library / "sub/crash.milk")]))
            self.assertIsNone(preset_warning(["b", "--preset", str(self.root / "unknown.milk")]))
            self.assertIsNone(preset_warning(["b", "--preset"]))

    def test_missing_checker_and_roots(self):
        with patch.dict(os.environ, {"HARMONIC_PROJECTM_CHECK": str(self.root / "none")}), \
                self.assertRaisesRegex(ValueError, "No projectM checker"):
            self.budget()
        with self.assertRaisesRegex(ValueError, "No such preset"):
            self.budget([self.root / "missing"])


@unittest.skipUnless(CHECKER.is_file() and shutil.which("ffmpeg"), "Build the optional projectM checker to run these checks")
class BatchCheckerTests(AudioBundleFixture):
    def test_batch_measures_each_preset_and_reports_failures(self):
        missing = self.root / "missing.milk"
        invalid = self.root / "invalid.milk"
        invalid.write_text("not a preset\n")
        result = subprocess.run([str(CHECKER), str(self.manifest), "--batch", "--frames", "20", "--width", "960",
                                 "--height", "720"], input=f"{PRESET}\n{missing}\n{invalid}\n{PRESET}\n",
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        header, *records = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(header["kind"], "harmonic.preset-gpu-batch.v1")
        self.assertEqual((header["width"], header["height"], header["warmup_frames"]), (960, 720, 5))
        self.assertTrue(header["gl_renderer"])
        self.assertEqual([item["status"] for item in records], ["ok", "unreadable", "unreadable", "ok"])
        first = records[0]
        self.assertEqual((first["frames"], first["measured_frames"], first["stopped_early"]), (20, 15, False))
        self.assertGreater(first["gpu_ms"]["p95"], 0)
        self.assertGreaterEqual(first["gpu_ms"]["max"], first["gpu_ms"]["p50"])
        self.assertEqual(first["sha256"], records[3]["sha256"])

    def test_batch_stops_early_and_refuses_single_mode_switches(self):
        result = subprocess.run([str(CHECKER), str(self.manifest), "--batch", "--frames", "40", "--width", "960",
                                 "--height", "720", "--stop-above-ms", "0.000001"], input=f"{PRESET}\n",
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout.splitlines()[1])
        self.assertEqual((record["stopped_early"], record["measured_frames"]), (True, 20))
        for arguments, message in ((["--batch", "--preset", str(PRESET)], "without --preset"),
                                   (["--preset", str(PRESET), "--output", str(self.root / "o"), "--stop-above-ms", "5"],
                                    "--batch only")):
            with self.subTest(arguments=arguments):
                result = subprocess.run([str(CHECKER), str(self.manifest), *arguments], text=True,
                                        capture_output=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
