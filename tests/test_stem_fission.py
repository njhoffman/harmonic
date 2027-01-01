import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

from harmonic_analysis import sam_musdb as musdb
from harmonic_analysis import stem_fission
from harmonic_analysis.sam_jobs import load_job, write_json
from test_sam_musdb import build_run, synthetic_stems

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("stem_fission_worker", ROOT / "workers/stem_fission/worker.py")
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)  # numpy and harmonic_analysis only: torch loads with the model

PROVENANCE = {"id": worker.MODEL_ID, "name": "v1-Small", "code_revision": worker.CODE_REVISION,
              "weights_sha256": {"encoder.pt": "1" * 64}}
SETTINGS = {"dtype": "fp16", "quality": "medium", "two_pass": True, "device": "cuda"}


def oracle(stems, meta):
    """A perfect separator for one job: the reference stems, silence for those not in the mix."""
    start, count = meta["start_sample"], meta["sample_count"]

    def separate(pcm):
        return {name: (stems[name][start:start + count] if name in meta["stems"]
                       else np.zeros_like(pcm)).astype(np.float32)
                for name in stem_fission.STEMS}
    return separate


def run_jobs(run, manifest, stems, output, names):
    for name in names:
        worker.run_job(run / "jobs" / name, output, oracle(stems, manifest["jobs"][name]),
                       provenance=PROVENANCE, settings=SETTINGS, runtime={"device_name": "test"})


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.stems = synthetic_stems()
        cls.run_dir, cls.manifest = build_run(cls.root, cls.stems)
        cls.names = sorted(name for name, meta in cls.manifest["jobs"].items()
                           if meta["case"] in ("mix", "no-bass"))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def setUp(self):
        self.output = Path(tempfile.mkdtemp(dir=self.root))

    def test_job_result_is_a_validated_report_and_mono_stems(self):
        name = self.names[0]
        run_jobs(self.run_dir, self.manifest, self.stems, self.output, [name])
        report = stem_fission.validate_result(self.run_dir / "jobs" / name, self.output / name)
        self.assertEqual(report["kind"], stem_fission.RESULT_KIND)
        self.assertEqual(set(report["stems"]), set(stem_fission.STEMS))
        self.assertEqual(report["model"]["id"], "facebook/stem-fission")
        self.assertEqual(report["runtime"]["device_name"], "test")
        self.assertFalse(list(self.output.glob(".*.partial")))

    def test_run_resumes_and_skips_finished_jobs(self):
        calls = []

        def separate(pcm):
            calls.append(len(pcm))
            return {name: np.zeros_like(pcm) for name in stem_fission.STEMS}

        jobs = [self.run_dir / "jobs" / name for name in self.names]
        (self.output / f".{self.names[1]}.partial").mkdir()  # left by an interrupted run
        first = worker.run(jobs[:1], self.output, separate, provenance=PROVENANCE, settings=SETTINGS,
                           runtime={}, log=lambda message: None)
        second = worker.run(jobs, self.output, separate, provenance=PROVENANCE, settings=SETTINGS,
                            runtime={}, log=lambda message: None)
        self.assertEqual((first["done"], second["done"], second["skipped"]), (1, 1, 1))
        self.assertEqual(len(calls), 2)
        self.assertFalse(list(self.output.glob(".*.partial")))

    def test_resume_refuses_another_model_settings_or_job(self):
        name = self.names[0]
        run_jobs(self.run_dir, self.manifest, self.stems, self.output, [name])
        job = self.run_dir / "jobs" / name

        def resume(job=job, **changes):
            options = {"provenance": PROVENANCE, "settings": SETTINGS, **changes}
            return worker.run([job], self.output, None, runtime={}, log=lambda message: None, **options)

        self.assertEqual(resume(settings={**SETTINGS, "device": "cpu", "two_pass": False})["skipped"], 1)
        with self.assertRaisesRegex(ValueError, "different model;"):
            resume(provenance={**PROVENANCE, "name": "v1-Large"})
        with self.assertRaisesRegex(ValueError, "different settings;"):
            resume(settings={**SETTINGS, "quality": "high"})
        changed = Path(tempfile.mkdtemp(dir=self.root)) / name
        shutil.copytree(job, changed)
        (changed / "job.json").write_text((changed / "job.json").read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "different job;"):
            resume(job=changed)
        (self.output / name / "report.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "unreadable report"):
            resume()

    def test_non_finite_output_is_refused_and_leaves_no_result(self):
        def broken(pcm):
            stems = {name: np.zeros_like(pcm) for name in stem_fission.STEMS}
            stems["bass"][0, 0] = np.nan
            return stems

        with self.assertRaisesRegex(ValueError, "non-finite"):
            worker.run_job(self.run_dir / "jobs" / self.names[0], self.output, broken,
                           provenance=PROVENANCE, settings=SETTINGS, runtime={})
        self.assertFalse((self.output / self.names[0]).exists())

    def test_validation_refuses_changed_stems_and_other_jobs(self):
        name, other = self.names[0], self.names[1]
        run_jobs(self.run_dir, self.manifest, self.stems, self.output, [name])
        with self.assertRaisesRegex(ValueError, "checksum identity"):
            stem_fission.validate_result(self.run_dir / "jobs" / other, self.output / name)
        wave = self.output / name / "drums.wav"
        wave.write_bytes(wave.read_bytes()[:-4] + b"\0\0\0\0")
        with self.assertRaisesRegex(ValueError, "drums: file or checksum"):
            stem_fission.validate_result(self.run_dir / "jobs" / name, self.output / name)

    def test_job_directories_are_found_one_by_one_or_by_parent(self):
        self.assertEqual(len(worker.job_dirs([self.run_dir / "jobs"])), len(self.manifest["jobs"]))
        self.assertEqual(worker.job_dirs([self.run_dir / "jobs" / self.names[0]])[0].name, self.names[0])
        with self.assertRaises(SystemExit):
            worker.job_dirs([self.root])


class FakeResponse(io.BytesIO):
    def __init__(self, body, length, status):
        super().__init__(body)
        self.headers, self.status = {"Content-Length": str(length)}, status


class WeightDownloadTests(unittest.TestCase):
    """Downloads against a stand-in server that can drop the connection."""
    BODY = bytes(range(256)) * 20

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.name = f"encoder-{hashlib.sha256(self.BODY).hexdigest()[:8]}.pt"
        self.partial = self.directory / f"{self.name}.partial"
        self.offsets, self.drops = [], []

    def open(self, request, timeout):
        offset = int(request.get_header("Range").removeprefix("bytes=").removesuffix("-"))
        self.offsets.append(offset)
        if offset >= len(self.BODY):
            raise OSError("HTTP Error 416")
        rest = self.BODY[offset:]
        return FakeResponse(rest[:self.drops.pop(0)] if self.drops else rest, len(rest), 206)

    def download(self):
        models = types.SimpleNamespace(WEIGHTS_URL="http://weights.invalid")
        modules = {"stem_fission": types.ModuleType("stem_fission"), "stem_fission.models": models}
        with patch.dict(sys.modules, modules), patch.object(worker, "weight_files", lambda model: [self.name]), \
                patch("urllib.request.urlopen", self.open), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return worker.download_weights("v1-Small", self.directory)

    def test_a_dropped_connection_resumes_where_it_stopped(self):
        self.drops = [1000]
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.offsets, [0, 1000])
        self.assertEqual((self.directory / self.name).read_bytes(), self.BODY)

    def test_a_complete_partial_is_kept_without_asking_again(self):
        self.partial.write_bytes(self.BODY)
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.offsets, [])
        self.assertTrue((self.directory / self.name).is_file())

    def test_wrong_content_is_removed(self):
        self.partial.write_bytes(b"wrong")
        self.assertEqual(self.download(), 1)
        self.assertEqual(list(self.directory.iterdir()), [])


class ScoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.stems = synthetic_stems()
        run, manifest = build_run(cls.root, cls.stems)
        # Scoring takes seconds a job: keep the cases the assertions need.
        cls.run_dir = cls.root / "scored-run"
        shutil.copytree(run, cls.run_dir)
        manifest["jobs"] = {name: meta for name, meta in manifest["jobs"].items() if meta["case"] in ("mix", "no-bass")}
        write_json(cls.run_dir / "manifest.json", manifest)
        cls.manifest = manifest
        cls.results = cls.root / "results"
        run_jobs(cls.run_dir, manifest, cls.stems, cls.results, sorted(manifest["jobs"]))
        cls.summary = stem_fission.score(cls.run_dir, cls.results, cls.root / "scores", log=lambda message: None)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_a_perfect_separation_scores_unit_gain_and_high_sdr(self):
        row = self.summary["jobs"]["test-artist-song-mix"]["vocals"]
        self.assertAlmostEqual(row["expected_gain_in_target"], 1, places=4)
        self.assertEqual(row["lag_ms"], 0)
        self.assertGreater(row["sdr_db"], 60)
        self.assertEqual(row["weak_windows"], 0)

    def test_a_silent_absent_stem_passes_the_absence_check(self):
        row = self.summary["jobs"]["test-artist-song-no-bass"]["bass"]
        self.assertTrue(row["absent_pass"])
        self.assertIsNone(row["sdr_db"])

    def test_scores_record_the_model_and_run_settings(self):
        score = json.loads((self.root / "scores" / "test-artist-song-mix.json").read_text())
        self.assertEqual(score["kind"], stem_fission.SCORE_KIND)
        self.assertEqual(score["model"]["name"], "v1-Small")
        self.assertEqual(set(score["targets"]), set(stem_fission.STEMS))

    def test_scoring_refuses_a_run_with_missing_results(self):
        partial = self.root / "partial-results"
        shutil.copytree(self.results, partial)
        shutil.rmtree(partial / "test-artist-song-mix")
        with self.assertRaisesRegex(ValueError, "1 of 2 jobs have no result"):
            stem_fission.score(self.run_dir, partial, self.root / "partial-scores", log=lambda message: None)


class SdrTests(unittest.TestCase):
    def test_sdr_counts_leakage_and_loss(self):
        rng = np.random.default_rng(1)
        reference, other = rng.standard_normal(48000), rng.standard_normal(48000)
        self.assertAlmostEqual(musdb.sdr_db(reference, reference + 0.1 * other), 20, delta=0.2)
        self.assertAlmostEqual(musdb.sdr_db(reference, 0.5 * reference), 10 * np.log10(4), places=6)
        self.assertEqual(musdb.sdr_db(reference, reference), 300)
        self.assertIsNone(musdb.sdr_db(np.zeros(10), np.ones(10)))


def row(gain=None, sdr=None, ratio=0.5, absent_pass=None):
    return {"expected_gain_in_target": gain, "expected_gain_at_lag": None, "target_over_input_rms": ratio,
            "lag_ms": 0.0, "absent_pass": absent_pass, "sdr_db": sdr, "weak_windows": 0, "windows": 20}


class CompareTests(unittest.TestCase):
    def test_engines_are_compared_over_shared_jobs_stem_by_stem(self):
        sam = {"jobs": {"a-mix": {"vocals_singing": row(0.9, 6.0), "vocals_man": row(0.5, 2.0),
                                  "vocals_woman": row(0.4, 1.0), "drums": row(0.8, 5.0), "bass": row(0.7, 4.0)},
                        "a-no-bass": {"bass": row(ratio=0.3, absent_pass=False)},
                        "only-sam-mix": {"drums": row(0.1, -5.0)}}}
        fission = {"jobs": {"a-mix": {"vocals": row(1.0, 12.0), "drums": row(1.0, 10.0),
                                      "bass": row(0.95, 9.0), "other": row(0.9, 7.0)},
                            "a-no-bass": {"bass": row(ratio=0.01, absent_pass=True)}}}
        comparison = stem_fission.compare(sam, fission)
        self.assertEqual(comparison["jobs"], 2)
        bass = comparison["stems"]["bass"]
        self.assertEqual((bass["stem_fission"]["absent_pass"], bass["sam:bass"]["absent_pass"]), (1, 0))
        self.assertEqual(comparison["stems"]["drums"]["sam:drums"]["sdr_median_db"], 5.0)  # only-sam-mix left out
        self.assertEqual(set(comparison["stems"]["vocals"]), {"stem_fission", "sam:vocals_singing", "sam:vocals_man",
                                                              "sam:vocals_woman"})
        lines = stem_fission.compare_lines(comparison)
        self.assertTrue(any(line.startswith("other   stem_fission") for line in lines))

    def test_summaries_without_shared_jobs_are_refused(self):
        with self.assertRaisesRegex(ValueError, "share no jobs"):
            stem_fission.compare({"jobs": {"a": {}}}, {"jobs": {"b": {}}})


if __name__ == "__main__":
    unittest.main()
