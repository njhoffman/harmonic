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
import pyarrow as pa
import pyarrow.ipc as ipc

from harmonic_analysis.analysis import analyze, decode_audio, sha256_file
from harmonic_analysis.bundle import read_bundle
from harmonic_analysis.catalog import import_track
from harmonic_analysis.sam_jobs import (PRESENCE_MODEL, PRESENCE_REVISION, load_job, presence_record, save_job,
                                        save_pair, write_json)
from harmonic_analysis.source_features import build_source_bundle

PLAYER = Path(os.environ.get("HARMONIC_PLAYER", "build/harmonic-player")).resolve()


@requires(shutil.which("ffmpeg"), "FFmpeg is required")
class SourceFeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.audio = self.root / "source.wav"
        signal = (13000 * np.sin(2 * np.pi * 440 * np.arange(96000) / 48000)).astype("<i2")
        with wave.open(str(self.audio), "wb") as handle:
            handle.setnchannels(2)
            handle.setsampwidth(2)
            handle.setframerate(48000)
            handle.writeframes(np.column_stack((signal, signal)).tobytes())
        self.mix = analyze(self.audio, self.root / "mix")
        m = json.loads(self.mix.read_text())
        samples = decode_audio(self.audio)
        self.start, self.count = 12345, 24000  # Intentionally not aligned to the mix hop.
        self.job = save_job(samples[self.start:self.start + self.count], self.root / "job",
                            source={**m["source"], "sample_count": len(samples)},
                            start_sample=self.start, targets={"drums": "drums playing"})
        job, excerpt = load_job(self.job)
        self.result = self.root / "result"
        self.result.mkdir()
        target = np.zeros(self.count, dtype=np.float32)
        target[4800], target[10000] = 2, -1.5
        pair = save_pair(self.result, "drums", target, excerpt.mean(axis=1) * 0.25,
                         excerpt.mean(axis=1), padding_limit=1)
        report = {k: job[k] for k in ("source", "start_sample", "sample_count", "settings", "seed",
                                      "semantics", "channel_reduction", "anchors", "model")}
        report["model"]["files_sha256"] = {k: "c" * 64 for k in ("config.json", "checkpoint.pt", "LICENSE")}
        report.update(schema_version=1, kind="harmonic.sam-audio-result.v1", sample_rate=48000, channels=1,
                      codec_hop_samples=1920, job_sha256=sha256_file(self.job),
                      worker_code_sha256="d" * 64, worker_lock_sha256="e" * 64,
                      auxiliary_text_model={"id": "google-t5/t5-base", "revision": "f" * 40},
                      pairs={"drums": {**pair, "description": "drums playing"}})
        write_json(self.result / "report.json", report)
        self.report = report
        self.output = build_source_bundle(self.mix, self.job, self.result, self.root / "sources")
        self.manifest = json.loads(self.output.read_text())

    def presence_bundle(self, prompt="drums playing", values=None, label=""):
        """The same result with presence measured: 14 raw frames, one of them codec padding."""
        result = self.root / f"presence-{prompt.replace(' ', '-')}{label}"
        shutil.copytree(self.result, result)
        job = json.loads(self.job.read_text())
        job["targets"] = {"drums": prompt}
        report = json.loads(json.dumps(self.report))
        report["pairs"]["drums"]["description"] = prompt
        if prompt != "drums playing":
            job_dir = result.parent / f"{result.name}-job"
            shutil.copytree(self.job.parent, job_dir)
            write_json(job_dir / "job.json", job)
            job_path = job_dir / "job.json"
            report["job_sha256"] = sha256_file(job_path)
        else:
            job_path = self.job
        report["presence_model"] = {"id": PRESENCE_MODEL, "revision": PRESENCE_REVISION, "frame_samples": 1920,
                                    "files_sha256": {"config.json": "1" * 64, "model.safetensors": "2" * 64}}
        report["pairs"]["drums"]["presence"] = presence_record(np.linspace(0, 1, 14) if values is None else values,
                                                               self.count)
        write_json(result / "report.json", report)
        return build_source_bundle(self.mix, job_path, result, self.root / f"{result.name}-bundle")

    def native(self, *args):
        return subprocess.run([str(PLAYER), str(self.output), *args], text=True, capture_output=True,
                              env=dict(os.environ, SDL_AUDIODRIVER="dummy"), timeout=25)

    def test_offset_impulse_gain_and_portability_without_separated_audio(self):
        manifest = read_bundle(self.output, sha256_file(self.audio))
        self.assertEqual(manifest["schema_version"], 4)
        self.assertIsNone(manifest["presence"])  # The result predates presence: unknown, not absent.
        self.assertEqual(manifest["gates"], {})  # No presence, no gate.
        self.assertEqual([s["role"] for s in manifest["streams"][1:]], ["target", "residual"])
        self.assertEqual(sha256_file(self.mix.parent / "mix.arrow"), sha256_file(self.output.parent / "mix.arrow"))
        stream = manifest["streams"][1]
        with ipc.open_file(str(self.output.parent / stream["artifact"])) as handle:
            table = handle.read_all()
        centers = table["sample_index"].to_numpy()
        np.testing.assert_array_equal(centers, self.start + np.arange(25) * 960)
        # An isolated 2.0 impulse in a 4096-sample mono window: no stereo downmix loss or rescaling.
        self.assertEqual(table["peak"][5].as_py(), 2.0)
        self.assertAlmostEqual(table["rms"][5].as_py(), 2 / np.sqrt(4096), places=8)
        self.assertEqual(stream["channels"], 1)
        self.assertEqual(stream["stats"]["peak"]["max"], 2.0)
        self.assertFalse(list(self.output.parent.glob("*.wav")))
        shutil.rmtree(self.job.parent)
        shutil.rmtree(self.result)
        moved = self.root / "moved"
        shutil.move(self.output.parent, moved)
        read_bundle(moved / "manifest.json", sha256_file(self.audio))

    def test_mutated_coverage_paths_indices_and_report_are_rejected(self):
        stream = self.manifest["streams"][1]
        for key, value in (("start_sample", self.start + 1), ("sample_count", self.count + 1),
                           ("artifact", "../outside.arrow"), ("channels", 2)):
            changed = json.loads(json.dumps(self.manifest))
            changed["streams"][1][key] = value
            write_json(self.output, changed)
            with self.assertRaises(ValueError):
                read_bundle(self.output, sha256_file(self.audio))
            if PLAYER.is_file():
                self.assertNotEqual(self.native("--inspect").returncode, 0)
        changed = json.loads(json.dumps(self.manifest))
        changed["analysis"]["band_edges_hz"][1] += 0.001
        write_json(self.output, changed)
        with self.assertRaisesRegex(ValueError, "frequency bands"):
            read_bundle(self.output, sha256_file(self.audio))
        if PLAYER.is_file():
            self.assertIn("frequency bands", self.native("--inspect").stderr)
        write_json(self.output, self.manifest)
        artifact = self.output.parent / stream["artifact"]
        with ipc.open_file(str(artifact)) as reader:
            table = reader.read_all()
        # Updating the file hash cannot disguise an off-by-one sample timeline.
        table = table.set_column(0, table.schema.field(0), pa.array(table["sample_index"].to_numpy() + 1))
        with pa.OSFile(str(artifact), "wb") as handle:
            with ipc.new_file(handle, table.schema) as writer:
                writer.write_table(table)
        self.manifest["streams"][1]["sha256"] = sha256_file(artifact)
        write_json(self.output, self.manifest)
        with self.assertRaisesRegex(ValueError, "sample indices"):
            read_bundle(self.output, sha256_file(self.audio))
        if PLAYER.is_file():
            self.assertIn("sample indices", self.native("--inspect").stderr)

    def test_adapter_refuses_overwrite_wrong_source_and_mix_catalog_reuse(self):
        with self.assertRaisesRegex(ValueError, "already exists"):
            build_source_bundle(self.mix, self.job, self.result, self.output.parent)
        report = self.result / "report.json"
        report.write_bytes(report.read_bytes() + b"\n")
        # The retained report is checksum protected even after WAVs have been discarded.
        saved = self.output.parent / "sam-report.json"
        saved.write_bytes(saved.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "report checksum"):
            read_bundle(self.output, sha256_file(self.audio))
        shutil.copyfile(report, saved)
        self.manifest["separation"]["sha256"] = sha256_file(saved)
        write_json(self.output, self.manifest)
        with self.assertRaisesRegex(ValueError, "mix catalog cache"):
            import_track(self.audio, self.root / "catalog.sqlite3", bundle=self.output)
        m = json.loads(self.mix.read_text())
        m["source"]["pcm_sha256"] = "0" * 64
        write_json(self.mix, m)
        destination = self.root / "refused"
        with self.assertRaisesRegex(ValueError, "different source"):
            build_source_bundle(self.mix, self.job, self.result, destination)
        self.assertFalse(destination.exists())

    @requires(PLAYER.is_file(), "Build the native player")
    def test_native_coverage_interpolation_and_original_audio_transport(self):
        for sample, covered in ((self.start - 1, False), (self.start, True),
                                (self.start + 4800, True), (self.start + self.count - 1, True),
                                (self.start + self.count, False)):
            result = self.native("--inspect", "--start", str(sample / 48000))
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(next(s for s in result.stdout.splitlines() if s.startswith("{")))
            item = data["source_features"][0]
            self.assertEqual(item["covered"], covered)
            if sample == self.start + 4800:
                self.assertAlmostEqual(item["rms"], 2 / np.sqrt(4096), places=8)
                self.assertEqual(item["peak"], 2)
            if not covered:
                self.assertNotIn("rms", item)  # Missing coverage is not a zero measurement.
        check = self.native("--audio-check")
        self.assertEqual(check.returncode, 0, check.stderr)
        artifact = self.output.parent / self.manifest["streams"][2]["artifact"]
        with artifact.open("ab") as handle:
            handle.write(b"corrupt")
        self.assertIn("feature checksum mismatch", self.native("--inspect").stderr)

    def test_presence_streams_keep_raw_probabilities_on_the_source_timeline(self):
        bundle = self.presence_bundle()
        manifest = read_bundle(bundle, sha256_file(self.audio))
        self.assertEqual(manifest["pipeline"], "harmonic.sam.features.v3")
        self.assertEqual(manifest["presence"]["model"], {"id": PRESENCE_MODEL, "revision": PRESENCE_REVISION})
        stream = manifest["streams"][3]
        self.assertEqual((stream["role"], stream["frames"], stream["reliability"]), ("presence", 13, "benchmarked"))
        with ipc.open_file(str(bundle.parent / stream["artifact"])) as handle:
            table = handle.read_all()
        np.testing.assert_array_equal(table["sample_index"].to_numpy(), self.start + np.arange(13) * 1920)
        np.testing.assert_array_equal(table["probability"].to_numpy(),
                                      np.linspace(0, 1, 14)[:13].astype(np.float32))
        report = json.loads((bundle.parent / "sam-report.json").read_text())
        for prompt, reliability in (("bass guitar playing", "low_confidence"), ("cowbell", "unbenchmarked")):
            other = read_bundle(self.presence_bundle(prompt), sha256_file(self.audio))
            self.assertEqual(other["streams"][3]["reliability"], reliability)

        # Changing the Arrow values and their file hash cannot disguise a report mismatch.
        artifact = bundle.parent / stream["artifact"]
        changed = table.set_column(1, table.schema.field(1),
                                   pa.array(np.roll(table["probability"].to_numpy(), 1), pa.float32()))
        with pa.OSFile(str(artifact), "wb") as handle:
            with ipc.new_file(handle, changed.schema) as writer:
                writer.write_table(changed)
        mutated = json.loads(bundle.read_text())
        mutated["streams"][3]["sha256"] = sha256_file(artifact)
        write_json(bundle, mutated)
        with self.assertRaisesRegex(ValueError, "differ from the separation report"):
            read_bundle(bundle, sha256_file(self.audio))
        for key, value in (("reliability", "low_confidence"), ("frame_samples", 960)):
            changed_manifest = json.loads(json.dumps(manifest))
            changed_manifest["streams"][3][key] = value
            write_json(bundle, changed_manifest)
            with self.assertRaisesRegex(ValueError, "presence stream provenance"):
                read_bundle(bundle, sha256_file(self.audio))
        downgraded = json.loads(json.dumps(manifest))
        downgraded.update(schema_version=2, pipeline="harmonic.sam.features.v1")
        write_json(bundle, downgraded)
        with self.assertRaisesRegex(ValueError, "cannot carry presence"):
            read_bundle(bundle, sha256_file(self.audio))
        self.assertTrue(report["pairs"]["drums"]["presence"]["raw_frames"] == 14)

    @requires(PLAYER.is_file(), "Build the native player")
    def test_native_presence_lookup_reliability_and_tamper_rejection(self):
        self.output = self.presence_bundle()
        manifest = json.loads(self.output.read_text())
        values = np.linspace(0, 1, 14).astype(np.float32)
        for sample, frame in ((self.start, 0), (self.start + 1919, 0), (self.start + 1920, 1),
                              (self.start + self.count - 1, 12), (self.start + self.count, None)):
            result = self.native("--inspect", "--start", repr(sample / 48000))
            self.assertEqual(result.returncode, 0, result.stderr)
            item = json.loads(next(s for s in result.stdout.splitlines() if s.startswith("{")))["source_features"]
            target = next(entry for entry in item if entry["name"] == "sam.drums.target")
            if frame is None:
                self.assertNotIn("presence", target)
            else:
                self.assertAlmostEqual(target["presence"], float(values[frame]), places=6)
                self.assertEqual(target["presence_reliability"], "benchmarked")
        frame = self.root / "presence.ppm"
        render = self.native("--start", repr((self.start + 4000) / 48000), "--render-check", str(frame))
        self.assertEqual(render.returncode, 0, render.stderr)
        for field, value, message in (("probabilities_sha256", "0" * 64, "presence stream provenance"),
                                      ("reliability", "certain", "presence stream provenance"),
                                      ("frames", 12, "presence frame count")):
            changed = json.loads(json.dumps(manifest))
            changed["streams"][3][field] = value
            write_json(self.output, changed)
            self.assertIn(message, self.native("--inspect").stderr)
        changed = json.loads(json.dumps(manifest))
        changed["presence"] = None
        write_json(self.output, changed)
        self.assertIn("presence provenance", self.native("--inspect").stderr)

    def features(self, bundle, role):
        with ipc.open_file(str(bundle.parent / f"sam-drums-{role}.arrow")) as handle:
            return handle.read_all()

    def test_presence_gate_streams_silence_closed_targets_and_keep_the_pair_sum(self):
        closed = self.presence_bundle(values=np.full(14, 0.1), label="-closed")
        manifest = read_bundle(closed, sha256_file(self.audio))
        self.assertEqual([s["role"] for s in manifest["streams"][1:]],
                         ["target", "residual", "presence", "gated_target", "gated_residual"])
        gate = manifest["gates"]["drums"]
        self.assertEqual((gate["kind"], gate["threshold"], gate["open_frames"]), ("presence_hold_ramp_v1", 0.16, 0))
        self.assertEqual(self.features(closed, "gated_target")["rms"].to_numpy().max(), 0)
        # Closed everywhere: the gated residual holds target + residual (the impulses come back).
        raw_target = self.features(closed, "target")["peak"].to_numpy()
        gated_residual = self.features(closed, "gated_residual")["peak"].to_numpy()
        self.assertGreater(gated_residual.max(), self.features(closed, "residual")["peak"].to_numpy().max())
        residual_peak = self.features(closed, "residual")["peak"].to_numpy().max()
        self.assertTrue(raw_target.max() - residual_peak <= gated_residual.max() <= raw_target.max() + residual_peak)

        opened = self.presence_bundle(values=np.full(14, 0.2), label="-open")
        manifest = read_bundle(opened, sha256_file(self.audio))
        self.assertEqual(manifest["gates"]["drums"]["open_frames"], 13)
        for column in ("rms", "peak", "onset"):
            np.testing.assert_array_equal(self.features(opened, "gated_target")[column].to_numpy(),
                                          self.features(opened, "target")[column].to_numpy())

        # No gate for prompts without a validated threshold.
        bass = read_bundle(self.presence_bundle("bass guitar playing"), sha256_file(self.audio))
        self.assertEqual(bass["gates"], {})
        self.assertNotIn("gated_target", [s.get("role") for s in bass["streams"]])

        for change, message in ((lambda m: m["gates"]["drums"].update(threshold=0.2), "presence gate mismatch"),
                                (lambda m: m["gates"]["drums"].update(open_frames_sha256="0" * 64), "presence gate mismatch"),
                                (lambda m: m["gates"].pop("drums"), "presence gate mismatch"),
                                (lambda m: m["streams"][4].update(wave_sha256="0" * 64), "stream provenance"),
                                (lambda m: m["streams"][4].update(gate="bass"), "stream provenance")):
            changed = json.loads(json.dumps(manifest))
            change(changed)
            write_json(opened, changed)
            with self.assertRaisesRegex(ValueError, message):
                read_bundle(opened, sha256_file(self.audio))

    @requires(PLAYER.is_file(), "Build the native player")
    def test_native_reads_gated_streams_and_rejects_gate_tampering(self):
        self.output = self.presence_bundle(values=np.full(14, 0.1), label="-native")
        manifest = json.loads(self.output.read_text())
        result = self.native("--inspect", "--start", repr((self.start + 4000) / 48000))
        self.assertEqual(result.returncode, 0, result.stderr)
        items = json.loads(next(s for s in result.stdout.splitlines() if s.startswith("{")))["source_features"]
        roles = {item["role"]: item for item in items}
        self.assertEqual(set(roles), {"target", "residual", "gated_target", "gated_residual"})
        self.assertEqual(roles["gated_target"]["rms"], 0)
        self.assertIn("presence", roles["gated_target"])
        for flags in ((), ("--raw-sources",), ("--sources", "residuals")):
            frame = self.root / f"gated{len(flags)}.ppm"
            render = self.native("--start", repr((self.start + 4000) / 48000), "--render-check", str(frame), *flags)
            self.assertEqual(render.returncode, 0, render.stderr)
        for change in (lambda m: m["gates"]["drums"].update(threshold=0.2),
                       lambda m: m["gates"]["drums"].update(open_frames_sha256="0" * 64),
                       lambda m: m["gates"]["drums"].update(open_frames=3),
                       lambda m: m["gates"].pop("drums"),
                       lambda m: m["streams"][4].update(gate="bass")):
            changed = json.loads(json.dumps(manifest))
            change(changed)
            write_json(self.output, changed)
            failure = self.native("--inspect")
            self.assertNotEqual(failure.returncode, 0)
            self.assertRegex(failure.stderr, "presence gate|stream set mismatch|stream provenance|role/target")

    @requires(PLAYER.is_file(), "Build the native player")
    def test_schema_two_bundles_remain_readable_with_presence_unknown(self):
        legacy = json.loads(self.output.read_text())
        del legacy["presence"], legacy["gates"]
        legacy.update(schema_version=2, pipeline="harmonic.sam.features.v1")
        write_json(self.output, legacy)
        read_bundle(self.output, sha256_file(self.audio))
        result = self.native("--inspect", "--start", repr((self.start + 100) / 48000))
        self.assertEqual(result.returncode, 0, result.stderr)
        item = json.loads(next(s for s in result.stdout.splitlines() if s.startswith("{")))["source_features"][0]
        self.assertTrue(item["covered"])
        self.assertNotIn("presence", item)
