import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

import numpy as np

from support import requires

from harmonic_analysis import sam_musdb as musdb
from harmonic_analysis.sam_jobs import (PRESENCE_FRAME_SAMPLES, PRESENCE_MODEL, PRESENCE_REVISION, SAMPLE_RATE,
                                       digest, load_job, new_directory, presence_record, save_pair, write_json)

SECONDS = 32  # the shortest track with a 20 s core and room for 30 s context


def synthetic_stems(seconds=SECONDS, seed=7):
    """Independent noise stems, identical in both channels, all active throughout."""
    rng = np.random.default_rng(seed)
    count = seconds * SAMPLE_RATE
    stems = {}
    for index, stem in enumerate(musdb.STEMS):
        mono = (0.1 * rng.standard_normal(count)).astype("<f4")
        stems[stem] = np.repeat(mono[:, None], 2, axis=1)
    return stems


def build_run(root, stems=None, name="Test Artist - Song"):
    manifest = musdb.new_manifest("synthetic.zip")
    with new_directory(root / "run") as run:
        musdb.write_track(run, manifest, name, f"test/{name}.stem.mp4", "0" * 64, stems or synthetic_stems())
        write_json(run / "manifest.json", manifest)
    return root / "run", manifest


PRESENCE_PROVENANCE = {"id": PRESENCE_MODEL, "revision": PRESENCE_REVISION, "frame_samples": PRESENCE_FRAME_SAMPLES,
                       "files_sha256": {"config.json": "1" * 64, "model.safetensors": "2" * 64}}


def write_results(run, manifest, results, estimate_for, presence_for=None):
    """Result directories as the worker writes them; estimate_for(job, target, mono) -> target wave.

    presence_for(job, target, frames) -> per-frame probabilities adds presence to every pair.
    """
    for job_name in manifest["jobs"]:
        job_path = run / "jobs" / job_name / "job.json"
        job, pcm = load_job(job_path)
        mono = pcm.mean(axis=1)
        output = results / job_name
        output.mkdir(parents=True)
        pairs = {}
        for target in job["targets"]:
            estimate = np.asarray(estimate_for(job_name, target, mono), "<f4")
            pair = save_pair(output, target, estimate, (mono - estimate).astype("<f4"), mono, padding_limit=0)
            pair["description"] = job["targets"][target]
            if presence_for:
                frames = -(-len(mono) // PRESENCE_FRAME_SAMPLES)
                pair["presence"] = presence_record(presence_for(job_name, target, frames), len(mono))
            pairs[target] = pair
        extra = {"presence_model": PRESENCE_PROVENANCE} if presence_for else {}
        write_json(output / "report.json", {**job, "kind": "harmonic.sam-audio-result.v1", "channels": 1,
                                            "job_sha256": digest(job_path), "codec_hop_samples": 1,
                                            "pairs": pairs, **extra})


class WindowTests(unittest.TestCase):
    def test_core_needs_twenty_active_seconds_with_context_room(self):
        levels = {stem: np.zeros(40) for stem in musdb.STEMS}
        self.assertEqual(musdb.pick_windows(levels), {"core": 5, "instrumental": None})
        levels["bass"][5:12] = -50  # inactive bass pushes the core past it
        self.assertEqual(musdb.pick_windows(levels)["core"], 12)
        short = {stem: np.zeros(30) for stem in musdb.STEMS}
        self.assertIsNone(musdb.pick_windows(short)["core"])

    def test_instrumental_needs_silent_vocals_and_active_drums(self):
        levels = {stem: np.zeros(40) for stem in musdb.STEMS}
        levels["vocals"][:] = -50
        levels["vocals"][20:30] = -70
        windows = musdb.pick_windows(levels)
        self.assertEqual(windows, {"core": None, "instrumental": 20})
        levels["drums"][20:25] = -50
        self.assertIsNone(musdb.pick_windows(levels)["instrumental"])

    def test_cases_cover_context_and_ablations(self):
        cases = musdb.cases_for({"core": 5, "instrumental": 1})
        self.assertEqual(sorted(cases), sorted(["mix", "vocal-only", "accompaniment-only", "no-drums", "no-bass",
                                                "mix-ctx10a", "mix-ctx10b", "mix-ctx30", "instrumental"]))
        self.assertEqual(cases["mix-ctx30"], (list(musdb.STEMS), 0, 30))
        self.assertEqual(cases["mix-ctx10b"][1], 15 * SAMPLE_RATE)
        self.assertEqual(cases["no-drums"][0], ["bass", "other", "vocals"])
        self.assertEqual(musdb.cases_for({"core": None, "instrumental": None}), {})

    def test_slug_matches_archived_track_directories(self):
        self.assertEqual(musdb.slug("Al James - Schoolboy Facination"), "al-james-schoolboy-facin")
        self.assertEqual(musdb.slug("Angels In Amplifiers - I'm Alright"), "angels-in-amplifiers-i-m")


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_jobs_are_stem_sums_with_provenance(self):
        stems = synthetic_stems()
        run, manifest = build_run(self.root, stems)
        track = manifest["tracks"]["test-artist-song"]
        self.assertEqual(track["windows"], {"core": 5, "instrumental": None})
        self.assertEqual(len(manifest["jobs"]), 8)
        meta = manifest["jobs"]["test-artist-song-no-drums"]
        job, pcm = load_job(run / "jobs" / "test-artist-song-no-drums")
        start = meta["start_sample"]
        expected = np.sum([stems[s] for s in meta["stems"]], axis=0, dtype=np.float32)[start:start + len(pcm)]
        self.assertTrue(np.array_equal(pcm, expected))
        self.assertEqual(sorted(job["source"]["stems"]), ["bass", "other", "vocals"])
        identity = job["source"]["stems"]["vocals"]
        self.assertEqual(identity["stream"], 4)
        self.assertEqual(identity["pcm_sha256"], hashlib.sha256(stems["vocals"].tobytes()).hexdigest())
        self.assertTrue(np.array_equal(np.load(run / "references" / "test-artist-song" / "bass.npy"), stems["bass"]))

    def test_without_provenance_matches_the_evidence_script_layout(self):
        manifest = musdb.new_manifest("synthetic.zip")
        with new_directory(self.root / "legacy") as run:
            musdb.write_track(run, manifest, "A - B", "test/A - B.stem.mp4", "0" * 64, synthetic_stems(),
                              provenance=False)
        job, _ = load_job(self.root / "legacy" / "jobs" / "a-b-mix")
        self.assertEqual(sorted(job["source"]), ["path", "pcm_sha256", "sample_count", "sha256"])

    @requires(shutil.which("ffmpeg"), "FFmpeg is required")
    def test_prepare_decodes_a_stem_archive(self):
        stem_file = self.root / "Test Artist - Song.stem.mp4"
        inputs, maps = [], []
        for index, frequency in enumerate((110, 220, 330, 440, 550)):  # mixture, drums, bass, other, vocals
            inputs += ["-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=44100:duration={SECONDS}"]
            maps += ["-map", f"{index}:a"]
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *inputs, *maps, "-c:a", "aac", "-b:a", "96k",
                        str(stem_file)], check=True, timeout=120)
        archive = self.root / "musdb18.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.write(stem_file, f"test/{stem_file.name}")
        log = []
        run = musdb.prepare(archive, ["Test Artist - Song"], self.root / "run", log=log.append)
        manifest = json.loads((run / "manifest.json").read_text())
        self.assertEqual(manifest["kind"], musdb.MANIFEST_KIND)
        track = manifest["tracks"]["test-artist-song"]
        self.assertEqual(track["member"], "test/Test Artist - Song.stem.mp4")
        self.assertEqual(track["member_sha256"], hashlib.sha256(stem_file.read_bytes()).hexdigest())
        self.assertIsNotNone(track["windows"]["core"])
        self.assertIn("8 jobs", log[0])
        bass = np.load(run / "references" / "test-artist-song" / "bass.npy")
        self.assertEqual(bass.shape, (track["sample_count"], 2))
        # The decoded bass stream is the 330 Hz tone, not another stream.
        spectrum = np.abs(np.fft.rfft(bass[SAMPLE_RATE:2 * SAMPLE_RATE, 0]))
        self.assertEqual(int(np.argmax(spectrum)), 330)
        with self.assertRaisesRegex(ValueError, "not in the archive"):
            musdb.prepare(archive, ["Missing"], self.root / "other")
        with self.assertRaisesRegex(ValueError, "already exists"):
            musdb.prepare(archive, ["Test Artist - Song"], self.root / "run")
        self.assertFalse((self.root / "other").exists())


class BestLagTests(unittest.TestCase):
    """best_lag against a brute-force linear correlation at the edges of its lag range."""

    def linear(self, estimate, reference, lag):
        # sum over m of estimate[m + lag] * reference[m], zero outside both signals
        start, stop = max(0, -lag), min(len(reference), len(estimate) - lag)
        return float(np.dot(estimate[start + lag:stop + lag], reference[start:stop]))

    def check(self, length, lag, reference_length=None):
        rng = np.random.default_rng(length + lag)
        reference = rng.standard_normal(reference_length or length)
        estimate = np.zeros(length)
        source = np.zeros(length)
        shared = min(length, len(reference))
        source[:shared] = reference[:shared]
        if lag >= 0:
            estimate[lag:] = source[:length - lag]
        else:
            estimate[:lag] = source[-lag:]
        estimate += 0.05 * rng.standard_normal(length)
        found, best, zero = musdb.best_lag(estimate, reference)
        scale = np.linalg.norm(estimate) * np.linalg.norm(reference)
        self.assertEqual(found, lag)
        self.assertAlmostEqual(best, self.linear(estimate, reference, lag) / scale, places=9)
        self.assertAlmostEqual(zero, self.linear(estimate, reference, 0) / scale, places=9)

    def test_extreme_lags_with_the_smallest_transform(self):
        # At the first length, length + MAX_LAG is exactly a power of two (the tightest
        # size that does not alias); one sample more needs the next power, and a
        # transform one sample short of length + MAX_LAG would alias there.
        base = (1 << 14) - musdb.MAX_LAG
        for length in (base, base + 1):
            for lag in (musdb.MAX_LAG, -musdb.MAX_LAG, 1, -1, 0):
                with self.subTest(length=length, lag=lag):
                    self.check(length, lag)

    def test_unequal_lengths(self):
        self.check(12000, -musdb.MAX_LAG, reference_length=12500)
        self.check(12500, musdb.MAX_LAG, reference_length=12000)


class ScoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.stems = synthetic_stems()
        cls.run_dir, cls.manifest = build_run(cls.root, cls.stems)
        cls.lag = 480  # 10 ms: the drums estimate arrives late

        def estimate(job_name, target, mono):
            meta = cls.manifest["jobs"][job_name]
            stem = musdb.EXPECTED[target]
            start, count = meta["start_sample"], meta["sample_count"]
            if stem not in meta["stems"]:
                return np.zeros_like(mono)  # a correctly silent absent target
            reference = cls.stems[stem][start:start + count].mean(axis=1)
            if stem == "drums":
                return np.concatenate([np.zeros(cls.lag, "<f4"), reference[:-cls.lag]])
            return reference

        cls.results = cls.root / "results"
        write_results(cls.run_dir, cls.manifest, cls.results, estimate)
        # Each 20 s job takes seconds to score: score only the jobs the
        # assertions need. The context comparison reads results for all of them.
        scored = cls.root / "scored-run"
        shutil.copytree(cls.run_dir, scored)
        manifest = json.loads((scored / "manifest.json").read_text())
        manifest["jobs"] = {name: meta for name, meta in manifest["jobs"].items()
                            if meta["case"] in ("mix", "no-drums", "no-bass")}
        write_json(scored / "manifest.json", manifest)
        cls.summary = musdb.score(scored, cls.results, cls.root / "scores")

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_present_targets_are_extracted_on_the_sample_grid(self):
        row = self.summary["jobs"]["test-artist-song-mix"]["vocals_man"]
        self.assertAlmostEqual(row["expected_gain_in_target"], 1, places=4)
        self.assertEqual(row["lag_ms"], 0)
        self.assertEqual(row["weak_windows"], 0)
        self.assertEqual(row["windows"], 20)  # whole 1 s windows; no lag trims nothing
        self.assertIsNone(row["absent_pass"])

    def test_constant_model_delay_is_measured_and_not_counted_as_dropout(self):
        score = json.loads((self.root / "scores" / "test-artist-song-mix.json").read_text())
        drums = score["targets"]["drums"]
        self.assertEqual(drums["timing"]["best_lag_samples"], self.lag)
        self.assertAlmostEqual(drums["timing"]["best_lag_ms"], 10)
        self.assertAlmostEqual(drums["gains_at_best_lag"]["drums"]["target"], 1, places=4)
        self.assertLess(drums["gains"]["drums"]["target"], 0.5)  # unaligned, the delay looks like loss
        self.assertTrue(all(window["target_gain"] > 0.99 for window in drums["windows"]))
        self.assertEqual(score["kind"], musdb.SCORE_KIND)
        self.assertEqual(score["quiet_stems"], [])

    def test_absent_targets_get_an_absence_check(self):
        row = self.summary["jobs"]["test-artist-song-no-drums"]["drums"]
        self.assertTrue(row["absent_pass"])
        self.assertIsNone(row["lag_ms"])
        self.assertEqual(row["windows"], 0)

    def single_job_run(self, directory, job_name):
        """A copy of the run that holds only one job, so a test can rescore it quickly."""
        copy = Path(directory) / "run"
        shutil.copytree(self.run_dir, copy)
        manifest = json.loads((copy / "manifest.json").read_text())
        manifest["jobs"] = {job_name: manifest["jobs"][job_name]}
        write_json(copy / "manifest.json", manifest)
        return copy, manifest

    def test_a_silent_present_target_is_scored_as_a_dropout(self):
        with tempfile.TemporaryDirectory() as directory:
            run, manifest = self.single_job_run(directory, "test-artist-song-mix")
            results = Path(directory) / "results"
            write_results(run, manifest, results, lambda job, target, mono: np.zeros_like(mono))
            summary = musdb.score(run, results, Path(directory) / "scores")
            row = summary["jobs"]["test-artist-song-mix"]["vocals_man"]
            self.assertEqual(row["expected_gain_in_target"], 0)
            self.assertEqual((row["weak_windows"], row["windows"]), (20, 20))
            score = json.loads((Path(directory) / "scores" / "test-artist-song-mix.json").read_text())
            timing = score["targets"]["vocals_man"]["timing"]
            self.assertEqual(timing, {"best_lag_samples": 0, "best_lag_ms": 0.0,
                                      "normalized_correlation_best": None, "normalized_correlation_zero": None})

    def test_scores_go_to_a_new_directory(self):
        with self.assertRaisesRegex(ValueError, "already exists"):
            musdb.score(self.run_dir, self.results, self.root / "scores")
        # Refused before scoring: missing results are never read.
        with self.assertRaisesRegex(ValueError, "already exists"):
            musdb.score(self.run_dir, self.root / "no-such-results", self.root / "scores")
        lines = musdb.summary_lines(self.summary)
        self.assertIn("test-artist-song-mix", lines)

    def test_context_comparison_through_the_command_line(self):
        cli = [sys.executable, "-m", "harmonic_analysis.sam_cli"]
        context = self.root / "context.json"
        for expected in (0, 1):
            result = subprocess.run([*cli, "musdb-context", self.run_dir, self.results, "--output", context],
                                    capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, expected, result.stderr)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        comparison = json.loads(context.read_text())
        vocals = comparison["test-artist-song"]["vocals_singing"]
        self.assertEqual(sorted(vocals), ["10s", "20s", "30s"])
        for config in vocals.values():
            self.assertAlmostEqual(config["expected_target_gain"], 1, places=4)
            self.assertEqual(sorted(config["bleed"]), ["bass", "drums", "other"])

    def test_references_that_do_not_reproduce_a_job_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory) / "run"
            shutil.copytree(self.run_dir, copy)
            bass = copy / "references" / "test-artist-song" / "bass.npy"
            np.save(bass, -np.load(bass), allow_pickle=False)
            with self.assertRaisesRegex(ValueError, "do not reproduce the job PCM"):
                musdb.score(copy, self.results, Path(directory) / "scores")

    def test_command_line_scores_and_refuses_overwrites(self):
        cli = [sys.executable, "-m", "harmonic_analysis.sam_cli"]
        with tempfile.TemporaryDirectory() as directory:
            run, _ = self.single_job_run(directory, "test-artist-song-no-bass")
            scores = Path(directory) / "scores"
            for expected in (0, 1):
                scored = subprocess.run([*cli, "score-musdb", run, self.results, "--output", scores],
                                        capture_output=True, text=True, timeout=300)
                self.assertEqual(scored.returncode, expected, scored.stderr)
            self.assertIn("already exists", scored.stderr)
            self.assertNotIn("Traceback", scored.stderr)
            summary = json.loads((scores / "summary.json").read_text())
            self.assertEqual(summary["jobs"]["test-artist-song-no-bass"],
                             self.summary["jobs"]["test-artist-song-no-bass"])


def summary_row(gain=None, at_lag=None, ratio=0.5, absent_pass=None):
    return {"expected_gain_in_target": gain, "target_over_input_rms": ratio, "lag_ms": 0.0,
            "expected_gain_at_lag": at_lag, "absent_pass": absent_pass, "weak_windows": 0, "windows": 20}


class AnalysisMetricTests(unittest.TestCase):
    def test_auc_ranks_and_needs_both_classes(self):
        self.assertEqual(musdb.auc([0.9, 0.8, 0.1, 0.2], [True, True, False, False]), 1.0)
        self.assertEqual(musdb.auc([0.1, 0.2, 0.9, 0.8], [True, True, False, False]), 0.0)
        self.assertAlmostEqual(musdb.auc([0.5, 0.9, 0.1, 0.7], [True, True, False, False]), 0.75)
        self.assertIsNone(musdb.auc([0.5, 0.6], [True, True]))
        self.assertIsNone(musdb.auc([], []))

    def test_sweep_picks_the_best_balanced_threshold_and_reports_upstream(self):
        sweep = musdb.threshold_sweep([0.9, 0.8, 0.05, 0.04], [True, True, False, False])
        self.assertEqual(sweep["best"]["threshold"], 0.06)  # the first grid value above every absent score
        self.assertEqual(sweep["best"]["balanced_accuracy"], 1.0)
        self.assertEqual(sweep["upstream_0.3"]["threshold"], 0.3)
        self.assertEqual(sweep["upstream_0.3"]["present_recall"], 1.0)
        one_class = musdb.threshold_sweep([0.9, 0.1], [True, True])
        self.assertIsNone(one_class["best"]["absent_recall"])
        self.assertIsNone(one_class["best"]["balanced_accuracy"])

    def test_separation_separates_absent_fill_in_from_present_gain(self):
        jobs = {"a-mix": {t: summary_row(gain=0.8, at_lag=0.9) for t in musdb.EXPECTED},
                "a-no-drums": {**{t: summary_row(gain=0.7) for t in musdb.EXPECTED},
                               "drums": summary_row(ratio=0.6, absent_pass=False)},
                "b-no-drums": {**{t: summary_row(gain=None) for t in musdb.EXPECTED},
                               "drums": summary_row(ratio=0.02, absent_pass=True)}}
        separation = musdb.separation_summary(jobs)
        self.assertEqual(separation["drums"], {"absent_targets": 2, "absent_pass": 1, "absent_ratio_median": 0.31,
                                               "present_targets": 1, "present_gain_median": 0.9,
                                               "present_gain_p10": 0.9})
        bass = separation["bass"]  # the gain at lag wins; then the in-target gain; a missing gain is skipped
        self.assertEqual((bass["present_targets"], bass["absent_targets"]), (2, 0))
        self.assertAlmostEqual(bass["present_gain_median"], 0.8)
        self.assertIsNone(bass["absent_ratio_median"])

    def test_context_summary_counts_the_best_length_per_track(self):
        def configs(g10, g20, g30):
            return {"10s": {"expected_target_gain": g10}, "20s": {"expected_target_gain": g20},
                    "30s": {"expected_target_gain": g30}}
        summary = musdb.context_summary({"a": {"drums": configs(0.9, 0.8, 0.7)},
                                         "b": {"drums": configs(0.5, 0.6, 0.7)}})
        self.assertEqual(summary["drums"]["best_count"], {"10s": 1, "30s": 1})
        self.assertAlmostEqual(summary["drums"]["median_gain"]["20s"], 0.7)


class AnalyzeTests(unittest.TestCase):
    """Presence ground truth comes from the case stems and from stem level (vocals silent for 3 s)."""

    QUIET = 3  # seconds of near-silent vocals at the track start: -60 dB, below the -40 dB rule

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        stems = synthetic_stems()
        stems["vocals"][:cls.QUIET * SAMPLE_RATE] *= 1e-3
        cls.run_dir, cls.manifest = build_run(cls.root, stems)

        def presence(job_name, target, frames):
            meta = cls.manifest["jobs"][job_name]
            family = musdb.EXPECTED[target]
            seconds = (meta["start_sample"] + np.arange(frames) * PRESENCE_FRAME_SAMPLES) // SAMPLE_RATE
            audible = (seconds >= cls.QUIET) | (family != "vocals")
            return np.where(audible & (family in meta["stems"]), 0.9, 0.05)

        cls.results = cls.root / "results"
        write_results(cls.run_dir, cls.manifest, cls.results, lambda job, target, mono: mono * 0.5, presence)
        cls.scores = cls.root / "scores"
        cls.scores.mkdir()
        jobs = {name: {t: summary_row(gain=0.8) if musdb.EXPECTED[t] in meta["stems"]
                       else summary_row(ratio=0.5, absent_pass=False) for t in musdb.EXPECTED}
                for name, meta in cls.manifest["jobs"].items()}
        write_json(cls.scores / "summary.json", {"absent_limit": musdb.ABSENT_LIMIT, "jobs": jobs})
        cls.selection = cls.root / "selection.json"
        write_json(cls.selection, {"reasons": {"Test Artist - Song": "quiet passages"}})
        cls.analysis = musdb.analyze(cls.run_dir, cls.results, cls.scores, selection=cls.selection)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_ground_truth_uses_case_stems_and_stem_level(self):
        seconds = sum(meta["sample_count"] for meta in self.manifest["jobs"].values()) // SAMPLE_RATE
        vocals = self.analysis["presence"]["vocals_singing"]
        silent = sum(1 for meta in self.manifest["jobs"].values() if "vocals" in meta["stems"]
                     for s in range(meta["start_sample"] // SAMPLE_RATE,
                                    (meta["start_sample"] + meta["sample_count"]) // SAMPLE_RATE) if s < self.QUIET)
        accompaniment = self.manifest["jobs"]["test-artist-song-accompaniment-only"]["sample_count"] // SAMPLE_RATE
        self.assertGreater(silent, 0)
        self.assertEqual(vocals["windows"], seconds)
        self.assertEqual(vocals["present"], seconds - silent - accompaniment)
        drums = self.analysis["presence"]["drums"]
        absent = sum(meta["sample_count"] for meta in self.manifest["jobs"].values()
                     if "drums" not in meta["stems"]) // SAMPLE_RATE
        self.assertEqual(drums["present"], seconds - absent)

    def test_separable_presence_gives_a_perfect_auc_and_threshold(self):
        for target, entry in self.analysis["presence"].items():
            self.assertEqual(entry["auc"], 1.0, target)
            self.assertEqual(entry["best"]["threshold"], 0.06, target)
            self.assertEqual(entry["best"]["balanced_accuracy"], 1.0, target)
            self.assertEqual(list(entry["by_group"]), ["quiet passages"])
            self.assertEqual(list(entry["by_track"]), ["test-artist-song"])

    def test_separation_prompts_and_groups(self):
        self.assertEqual(self.analysis["kind"], musdb.ANALYSIS_KIND)
        self.assertNotIn("context", self.analysis)
        drums = self.analysis["separation"]["drums"]
        self.assertEqual((drums["absent_targets"], drums["absent_pass"]), (2, 0))  # vocal-only and no-drums
        self.assertEqual(self.analysis["vocal_prompts_by_group"],
                         {"quiet passages": {t: 0.8 for t in musdb.VOCAL_PROMPTS}})
        ungrouped = musdb.analyze(self.run_dir, self.results, self.scores)
        self.assertEqual(list(ungrouped["vocal_prompts_by_group"]), ["all"])
        self.assertTrue(any("PRESENCE" in line for line in musdb.analysis_lines(self.analysis)))

    def test_results_without_presence_or_unknown_scored_jobs_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            results = Path(directory) / "results"
            write_results(self.run_dir, self.manifest, results, lambda job, target, mono: mono * 0.5)
            with self.assertRaisesRegex(ValueError, "has no presence probabilities"):
                musdb.analyze(self.run_dir, results, self.scores)
            scores = Path(directory) / "scores"
            scores.mkdir()
            write_json(scores / "summary.json", {"jobs": {"other-track-mix": {}}})
            with self.assertRaisesRegex(ValueError, "not in the run: other-track-mix"):
                musdb.analyze(self.run_dir, self.results, scores)

    def test_command_line_analyzes_with_context_and_refuses_overwrites(self):
        cli = [sys.executable, "-m", "harmonic_analysis.sam_cli"]
        context = self.root / "context.json"
        write_json(context, {"test-artist-song": {t: {k: {"expected_target_gain": 0.8, "bleed": {}}
                                                      for k in ("10s", "20s", "30s")} for t in musdb.EXPECTED}})
        output = self.root / "analysis.json"
        for expected in (0, 1):
            result = subprocess.run([*cli, "analyze-musdb", self.run_dir, self.results, self.scores,
                                     "--context", context, "--selection", self.selection, "--output", output],
                                    capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, expected, result.stderr)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        analysis = json.loads(output.read_text())
        self.assertEqual(analysis["presence"], self.analysis["presence"])
        self.assertEqual(analysis["context"]["drums"]["best_count"], {"10s": 1})


class RetargetTests(unittest.TestCase):
    """A prepared run copied with alternative prompts keeps its PCM, and scoring follows its expected stems."""

    TARGETS = [("bass_guitar", "bass", "bass guitar playing"), ("bass_line", "bass", "bass line")]

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.stems = synthetic_stems()
        cls.source, cls.original = build_run(cls.root, cls.stems)
        cls.run_dir = musdb.retarget(cls.source, cls.root / "bass", cls.TARGETS, cases=["mix", "no-bass"],
                                     log=lambda line: None)
        cls.manifest = musdb.load_manifest(cls.run_dir)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_jobs_keep_their_pcm_and_carry_the_new_prompts(self):
        self.assertEqual(sorted(self.manifest["jobs"]), ["test-artist-song-mix", "test-artist-song-no-bass"])
        self.assertEqual(self.manifest["targets"], {"bass_guitar": "bass guitar playing", "bass_line": "bass line"})
        self.assertEqual(musdb.target_stems(self.manifest), {"bass_guitar": "bass", "bass_line": "bass"})
        self.assertEqual(self.manifest["retargeted_from"]["targets"], musdb.TARGETS)
        for name in self.manifest["jobs"]:
            old, old_pcm = load_job(self.source / "jobs" / name / "job.json")
            new, new_pcm = load_job(self.run_dir / "jobs" / name / "job.json")
            np.testing.assert_array_equal(new_pcm, old_pcm)
            self.assertEqual((new["source"], new["start_sample"], new["seed"]),
                             (old["source"], old["start_sample"], old["seed"]))
            self.assertEqual(new["targets"], self.manifest["targets"])
        bass = self.run_dir / "references" / "test-artist-song" / "bass.npy"
        np.testing.assert_array_equal(np.load(bass), np.load(self.source / "references" / "test-artist-song" / "bass.npy"))

    def test_scoring_and_presence_follow_the_expected_stems(self):
        def estimate(job_name, target, mono):
            meta = self.manifest["jobs"][job_name]
            if "bass" not in meta["stems"]:
                return mono * 0.5  # fill-in, as SAM does for an absent target
            start, count = meta["start_sample"], meta["sample_count"]
            return self.stems["bass"][start:start + count].mean(axis=1)

        def presence(job_name, target, frames):
            return np.full(frames, 0.9 if "bass" in self.manifest["jobs"][job_name]["stems"] else 0.1)

        with tempfile.TemporaryDirectory() as directory:
            results = Path(directory) / "results"
            write_results(self.run_dir, self.manifest, results, estimate, presence)
            summary = musdb.score(self.run_dir, results, Path(directory) / "scores")
            for target in ("bass_guitar", "bass_line"):
                self.assertAlmostEqual(summary["jobs"]["test-artist-song-mix"][target]["expected_gain_in_target"],
                                       1, places=4)
                self.assertFalse(summary["jobs"]["test-artist-song-no-bass"][target]["absent_pass"])
            analysis = musdb.analyze(self.run_dir, results, Path(directory) / "scores")
            self.assertEqual(list(analysis["presence"]), ["bass_guitar", "bass_line"])
            self.assertEqual(analysis["presence"]["bass_line"]["auc"], 1.0)
            self.assertEqual(analysis["separation"]["bass_line"]["absent_targets"], 1)
            self.assertEqual(analysis["vocal_prompts_by_group"], {})
            self.assertTrue(any("bass_line" in line for line in musdb.analysis_lines(analysis)))

    def test_bad_target_sets_and_cases_are_refused(self):
        for spec in ("bass", "bass=keys:bass line", "bass=bass:", "=bass:bass"):
            with self.assertRaisesRegex(ValueError, "NAME=STEM:PROMPT"):
                musdb.parse_target(spec)
        self.assertEqual(musdb.parse_target("low=bass:low bass notes"), ("low", "bass", "low bass notes"))
        for targets, cases, message in ((self.TARGETS, ["mix", "karaoke"], "Cases not in the run: karaoke"),
                                        (self.TARGETS * 2, None, "distinct"),
                                        ([("Bass", "bass", "bass")], None, "short lowercase name")):
            with self.assertRaisesRegex(ValueError, message):
                musdb.retarget(self.source, self.root / "refused", targets, cases=cases, log=lambda line: None)
        self.assertFalse((self.root / "refused").exists())
        custom = {**self.original, "targets": {"x": "bass line"}}
        with self.assertRaisesRegex(ValueError, "no expected stems"):
            musdb.target_stems({k: v for k, v in custom.items() if k != "expected"})
        with self.assertRaisesRegex(ValueError, "do not match"):
            musdb.target_stems(custom)
        self.assertEqual(musdb.target_stems({"targets": musdb.TARGETS}), musdb.EXPECTED)  # archived runs

    def test_command_line_retargets_and_refuses_overwrites(self):
        cli = [sys.executable, "-m", "harmonic_analysis.sam_cli", "retarget-musdb", self.source,
               "--target", "low=bass:low bass notes", "--case", "accompaniment-only", "--case", "vocal-only",
               "--output", self.root / "cli"]
        for expected in (0, 1):
            result = subprocess.run(cli, capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, expected, result.stderr)
        self.assertIn("already exists", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        manifest = musdb.load_manifest(self.root / "cli")
        self.assertEqual({m["case"] for m in manifest["jobs"].values()}, {"accompaniment-only", "vocal-only"})
        self.assertEqual(manifest["expected"], {"low": "bass"})


if __name__ == "__main__":
    unittest.main()
