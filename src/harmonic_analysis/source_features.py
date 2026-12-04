"""Adapt validated SAM WAV pairs to immutable excerpt or full-song feature streams."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc

from . import __version__
from .analysis import BAND_COUNT, HOP_SIZE, extract_features, feature_table, sha256_file, stats
from .bundle import SAM_PIPELINE_V3, presence_manifest, presence_reliability, read_bundle
from .presence_gate import gain_curve, gate_pair, gate_record, gate_threshold, open_frames
from .sam_chunks import PLAN_KIND, load_plan, validate_song_result
from .sam_jobs import (JOB_KIND, PRESENCE_FRAME_SAMPLES, load_job, new_directory, presence_values, read_wave,
                       validate_result, write_json)
from .terminal import Progress


def build_source_bundle(mix: Path, job: Path, result: Path, output: Path, *, audio: Path | None = None) -> Path:
    mix = mix.resolve()
    if mix.is_dir():
        mix /= "manifest.json"
    job = job.resolve()
    if job.is_dir():
        job /= "plan.json" if (job / "plan.json").is_file() else "job.json"
    result = result.resolve()
    if result.is_dir():
        result /= "report.json"
    output = output.resolve()
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    initial = json.loads(mix.read_text())
    try:
        source = (audio or Path(initial["source"]["path"])).resolve()
    except (KeyError, TypeError) as error:
        raise ValueError("Invalid mix bundle source metadata") from error
    source_hash = sha256_file(source)
    mix_hash, job_hash, report_hash = (sha256_file(p) for p in (mix, job, result))
    payload = json.loads(job.read_text())
    kind = payload.get("kind") if isinstance(payload, dict) else None
    if kind == PLAN_KIND:
        validator, loader = validate_song_result, load_plan
    elif kind == JOB_KIND:
        validator, loader = validate_result, load_job
    else:
        raise ValueError(f"Unsupported SAM job or song plan kind in {job}")
    manifest = read_bundle(mix, source_hash)
    if manifest["schema_version"] != 1:
        raise ValueError("Use an original schema-1 mix bundle as the adapter input")
    report = validator(job, result)
    prepared, input_samples = loader(job)
    del input_samples
    if (any(report["source"][k] != manifest["source"][k] for k in ("sha256", "pcm_sha256"))
            or report["source"]["sample_count"] != manifest["audio"]["sample_count"]):
        raise ValueError("SAM result and mix bundle have different source identities/timebases")
    frames = (report["sample_count"] + HOP_SIZE - 1) // HOP_SIZE
    with new_directory(output) as temporary:
        shutil.copyfile(mix.parent / "mix.arrow", temporary / "mix.arrow")
        shutil.copyfile(result, temporary / "sam-report.json")
        manifest["schema_version"] = 4
        manifest["pipeline"] = SAM_PIPELINE_V3
        # None: the result predates presence measurement, so presence is unknown (not absent).
        manifest["presence"] = presence_manifest(report)
        manifest["gates"] = {}
        manifest["source"]["path"] = str(source)
        manifest["feature_extraction"] = {"app_version": __version__, "numpy_version": np.__version__,
                                          "pyarrow_version": pa.__version__,
                                          "code_sha256": sha256_file(Path(__file__)),
                                          "mix_manifest_sha256": mix_hash,
                                          "gain_correction": "none", "latency_correction_samples": 0}
        manifest["separation"] = {"artifact": "sam-report.json", "sha256": report_hash}
        measured = manifest["presence"] is not None
        gated = [name for name in prepared["targets"]
                 if measured and gate_threshold(report["pairs"][name]["description"]) is not None]
        total = frames * 2 * (len(report["pairs"]) + len(gated))
        with Progress("Extracting source feature frames", total) as progress:
            done = 0

            def write_stream(samples: np.ndarray, name: str, role: str, provenance: dict) -> None:
                nonlocal done
                features = extract_features(samples[:, None], progress=lambda n: progress.update(done + n))
                features["sample_index"] += report["start_sample"]
                stream_name = f"sam.{name}.{role}"
                artifact = f"sam-{name}-{role}.arrow"
                table = feature_table(features, stream_name, version=2)
                with pa.OSFile(str(temporary / artifact), "wb") as handle:
                    with ipc.new_file(handle, table.schema) as writer:
                        writer.write_table(table)
                manifest["streams"].append({
                    "name": stream_name, "target": name, "role": role, "prompt": report["pairs"][name]["description"],
                    "artifact": artifact, "sha256": sha256_file(temporary / artifact), **provenance,
                    "frames": frames, "bands": BAND_COUNT,
                    "start_sample": report["start_sample"], "sample_count": report["sample_count"],
                    "channels": 1, "channel_reduction": "mono_no_gain_normalization",
                    "stats": {key: stats(features[key]) for key in ("rms", "peak", "onset", "spectrum")}})
                done += frames

            for name in prepared["targets"]:
                pair = report["pairs"][name]
                waves = {}
                for role in ("target", "residual"):
                    wave = result.parent / pair[role]["artifact"]
                    waves[role] = read_wave(wave)
                    if sha256_file(wave) != pair[role]["sha256"]:
                        raise ValueError("Returned waveform changed during feature extraction")
                    write_stream(waves[role], name, role, {"wave_sha256": pair[role]["sha256"]})
                if measured:
                    manifest["streams"].append(write_presence(temporary, name, pair, report))
                if name in gated:
                    state = open_frames(presence_values(pair["presence"], report["sample_count"]),
                                        gate_threshold(pair["description"]))
                    gain = gain_curve(state, report["sample_count"])
                    gated_target, gated_residual = gate_pair(waves["target"], waves["residual"], gain)
                    manifest["gates"][name] = gate_record(pair["description"], state)
                    for role, samples in (("gated_target", gated_target), ("gated_residual", gated_residual)):
                        write_stream(samples, name, role, {"gate": name})
        write_json(temporary / "manifest.json", manifest)
        # Recheck the actual published artifacts and their provenance, including the mix copy.
        read_bundle(temporary / "manifest.json", source_hash)
        validator(job, result)
        if any(sha256_file(p) != h for p, h in ((mix, mix_hash), (job, job_hash), (result, report_hash), (source, source_hash))):
            raise ValueError("Inputs changed during source feature extraction")
    return output / "manifest.json"


def write_presence(directory: Path, name: str, pair: dict, report: dict) -> dict:
    record = pair["presence"]
    values = presence_values(record, report["sample_count"])
    stream_name = f"sam.{name}.presence"
    artifact = f"sam-{name}-presence.arrow"
    indices = report["start_sample"] + np.arange(len(values), dtype=np.int64) * PRESENCE_FRAME_SAMPLES
    table = pa.table({"sample_index": pa.array(indices, pa.int64()), "probability": pa.array(values, pa.float32())},
                     metadata={b"harmonic.schema_version": b"3", b"harmonic.stream": stream_name.encode()})
    with pa.OSFile(str(directory / artifact), "wb") as handle:
        with ipc.new_file(handle, table.schema) as writer:
            writer.write_table(table)
    return {"name": stream_name, "target": name, "role": "presence", "prompt": pair["description"],
            "artifact": artifact, "sha256": sha256_file(directory / artifact),
            "start_sample": report["start_sample"], "sample_count": report["sample_count"],
            "frames": record["frames"], "frame_samples": PRESENCE_FRAME_SAMPLES,
            "probabilities_sha256": record["sha256"], "reliability": presence_reliability(pair["description"])}
