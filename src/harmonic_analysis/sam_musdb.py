"""MUSDB18 multi-target SAM benchmark: prepare jobs, score results, compare context, analyze.

A run directory holds `manifest.json`, full-length decoded reference stems in
`references/<track>/<stem>.npy`, and one job per case in `jobs/<track>-<case>/`.
Every case input is a sum of decoded stems, so the references reproduce each
job exactly on its 48 kHz sample grid. Scoring removes each stream's excerpt
mean (as `sam_benchmark` v2 does), aligns each target to its reference at the
best lag within +/-100 ms, and stays on the original sample grid.

This is the project form of the 2026-11-26 evidence scripts under
`data/aws-gpu/musdb-run/`; it reproduces their scores exactly. `analyze` is the
project form of `data/aws-gpu/musdb-wide-run/analyze.py` (presence AUC and
thresholds, absent-target fill-in, vocal prompts by group, context lengths).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

import numpy as np

from .sam_benchmark import _gains
from .sam_jobs import (SAMPLE_RATE, digest, load_job, new_directory, presence_values, read_wave, refuse_existing,
                       save_job, check_targets, validate_presence, validate_result, write_json)

MANIFEST_KIND = "harmonic.musdb-run.v1"
SCORE_KIND = "harmonic.musdb-benchmark.v1"
STEMS = {"drums": 1, "bass": 2, "other": 3, "vocals": 4}  # stream 0 is the mixture
TARGETS = {"vocals_man": "man singing", "vocals_woman": "woman singing",
           "vocals_singing": "singing voice", "drums": "drums playing", "bass": "bass guitar playing"}
EXPECTED = {"vocals_man": "vocals", "vocals_woman": "vocals", "vocals_singing": "vocals",
            "drums": "drums", "bass": "bass"}
SECOND = SAMPLE_RATE
ACTIVE_DB = -40.0  # stem RMS relative to the track's loudest stem second
MAX_LAG = SAMPLE_RATE // 10  # +-100 ms
ABSENT_LIMIT = 0.05
PRESENT_DB = -60.0  # stems quieter than this relative to the input count as absent
WINDOW = SAMPLE_RATE  # 1 s windows for dropout counting
CORE_SECONDS = 20


def decode_stem(path: Path, stream: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", f"0:a:{stream}",
                          "-vn", "-ac", "2", "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24].strip("-")


def second_levels(stems: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    count = min(len(s) for s in stems.values()) // SECOND
    rms_values = {name: np.sqrt(np.mean(np.square(s[:count * SECOND].reshape(count, SECOND, 2), dtype=np.float64),
                                        axis=(1, 2))) for name, s in stems.items()}
    peak = max(float(r.max()) for r in rms_values.values())
    return {name: 20 * np.log10(np.maximum(r, 1e-12) / peak) for name, r in rms_values.items()}


def pick_windows(levels: dict[str, np.ndarray]) -> dict[str, int | None]:
    """Pick a fully active 20 s core (with room for 30 s context) and a 10 s instrumental."""
    active = {name: db > ACTIVE_DB for name, db in levels.items()}
    seconds = len(levels["vocals"])
    full = active["vocals"] & active["drums"] & active["bass"]
    # 30 s context window [s-5, s+25) must fit; the 20 s core [s, s+20) is fully active.
    core = next((s for s in range(5, seconds - 25) if full[s:s + CORE_SECONDS].all()), None)
    silent = levels["vocals"] < -60.0
    instrumental = next((s for s in range(seconds - 10)
                         if silent[s:s + 10].all() and active["drums"][s:s + 10].mean() > 0.8), None)
    return {"core": core, "instrumental": instrumental}


def cases_for(windows: dict[str, int | None]) -> dict[str, tuple[list[str], int, int]]:
    """Case name -> (included stems, start sample, seconds)."""
    cases = {}
    if windows["core"] is not None:
        core = windows["core"] * SECOND
        cases = {
            "mix": (list(STEMS), core, 20),
            "vocal-only": (["vocals"], core, 20),
            "accompaniment-only": (["drums", "bass", "other"], core, 20),
            "no-drums": (["bass", "other", "vocals"], core, 20),
            "no-bass": (["drums", "other", "vocals"], core, 20),
            "mix-ctx10a": (list(STEMS), core, 10),
            "mix-ctx10b": (list(STEMS), core + 10 * SECOND, 10),
            "mix-ctx30": (list(STEMS), core - 5 * SECOND, 30),
        }
    if windows["instrumental"] is not None:
        cases["instrumental"] = (list(STEMS), windows["instrumental"] * SECOND, 10)
    return cases


def _pcm_sha256(pcm: np.ndarray) -> str:
    return hashlib.sha256(memoryview(np.ascontiguousarray(pcm)).cast("B")).hexdigest()


def target_stems(manifest: dict) -> dict[str, str]:
    """Target name -> the stem it should extract. Runs prepared before `expected` existed use the default set."""
    expected = manifest.get("expected")
    if expected is None:
        if manifest.get("targets", TARGETS) != TARGETS:
            raise ValueError("The run has custom targets but no expected stems")
        return dict(EXPECTED)
    if set(expected) != set(manifest["targets"]) or not set(expected.values()) <= set(STEMS):
        raise ValueError("The run's expected stems do not match its targets")
    return dict(expected)


def write_track(run: Path, manifest: dict, name: str, member: str, member_sha256: str,
                stems: dict[str, np.ndarray], *, provenance: bool = True) -> int:
    """Write one track's references and jobs into an open run directory; return the job count.

    `provenance=False` omits `source.stems`, reproducing jobs prepared before
    stem provenance existed (used to check archived runs).
    """
    track = slug(name)
    length = min(len(s) for s in stems.values())
    stems = {stem: s[:length] for stem, s in stems.items()}
    refs = run / "references" / track
    refs.mkdir(parents=True, exist_ok=False)
    for stem, samples in stems.items():
        np.save(refs / f"{stem}.npy", samples, allow_pickle=False)
    windows = pick_windows(second_levels(stems))
    manifest["tracks"][track] = {"name": name, "member": member, "member_sha256": member_sha256,
                                 "sample_count": length, "windows": windows}
    identities = {stem: {"member": member, "member_sha256": member_sha256, "stream": STEMS[stem],
                         "pcm_sha256": _pcm_sha256(samples)} for stem, samples in stems.items()}
    cases = cases_for(windows)
    for case, (included, start, seconds) in cases.items():
        full = np.sum([stems[s] for s in included], axis=0, dtype=np.float32).astype("<f4")
        checksum = _pcm_sha256(full)
        source = {"path": f"<musdb18 {name} {'+'.join(included)}>", "sha256": checksum,
                  "pcm_sha256": checksum, "sample_count": length}
        if provenance:
            source["stems"] = {stem: identities[stem] for stem in included}
        job = f"{track}-{case}"
        save_job(np.ascontiguousarray(full[start:start + seconds * SECOND]), run / "jobs" / job,
                 source=source, start_sample=start, targets=manifest["targets"])
        manifest["jobs"][job] = {"track": track, "case": case, "stems": included,
                                 "start_sample": start, "sample_count": seconds * SECOND}
    return len(cases)


def new_manifest(archive_name: str) -> dict:
    return {"kind": MANIFEST_KIND, "archive": archive_name, "targets": TARGETS, "expected": EXPECTED,
            "active_db": ACTIVE_DB, "tracks": {}, "jobs": {}}


def parse_target(spec: str) -> tuple[str, str, str]:
    """NAME=STEM:PROMPT, e.g. `bass_line=bass:bass line`."""
    name, _, rest = spec.partition("=")
    stem, _, prompt = rest.partition(":")
    if not name or stem not in STEMS or not prompt.strip():
        raise ValueError(f"Expected NAME=STEM:PROMPT with STEM one of {', '.join(STEMS)}: {spec!r}")
    return name, stem, prompt.strip()


def retarget(run: Path, output: Path, targets: list[tuple[str, str, str]], *,
             cases: list[str] | None = None, log=print) -> Path:
    """Copy a prepared run with another target set (same PCM, sources, starts and seeds).

    References are hard-linked when the filesystem allows it. `cases` keeps only those
    cases (all when omitted). The result needs a new GPU run: results are bound to job hashes.
    """
    refuse_existing(output)
    manifest = load_manifest(run)
    prompts = {name: prompt for name, _, prompt in targets}
    if len(prompts) != len(targets):
        raise ValueError("Target names must be distinct")
    check_targets(prompts)
    jobs = {name: meta for name, meta in sorted(manifest["jobs"].items()) if cases is None or meta["case"] in cases}
    unknown = sorted(set(cases or ()) - {meta["case"] for meta in manifest["jobs"].values()})
    if unknown or not jobs:
        raise ValueError("No jobs selected" if not unknown else "Cases not in the run: " + ", ".join(unknown))
    retargeted = {**manifest, "targets": prompts, "expected": {name: stem for name, stem, _ in targets},
                  "jobs": jobs, "retargeted_from": {"manifest_sha256": digest(run / "manifest.json"),
                                                    "targets": manifest["targets"]}}
    tracks = sorted({meta["track"] for meta in jobs.values()})
    retargeted["tracks"] = {track: manifest["tracks"][track] for track in tracks}
    with new_directory(output) as destination:
        for track in tracks:
            (destination / "references" / track).mkdir(parents=True)
            for stem in STEMS:
                source = run / "references" / track / f"{stem}.npy"
                try:
                    os.link(source, destination / "references" / track / f"{stem}.npy")
                except OSError:
                    shutil.copyfile(source, destination / "references" / track / f"{stem}.npy")
        for index, (name, meta) in enumerate(jobs.items(), 1):
            job, pcm = load_job(run / "jobs" / name / "job.json")
            save_job(np.ascontiguousarray(pcm), destination / "jobs" / name, source=job["source"],
                     start_sample=job["start_sample"], targets=prompts, seed=job["seed"])
            log(f"{index}/{len(jobs)} {name}")
        write_json(destination / "manifest.json", retargeted)
    return output.resolve()


def prepare(archive: Path, names: list[str], output: Path, *, log=print) -> Path:
    """Decode named tracks from a MUSDB18 zip (`*.stem.mp4` members) into a new run directory."""
    if not names:
        raise ValueError("Name at least one MUSDB18 track")
    manifest = new_manifest(archive.name)
    with zipfile.ZipFile(archive) as bundle:
        members = {Path(m).name.removesuffix(".stem.mp4"): m for m in bundle.namelist() if m.endswith(".stem.mp4")}
        missing = [name for name in names if name not in members]
        if missing:
            raise ValueError("Tracks not in the archive: " + ", ".join(missing))
        if len({slug(name) for name in names}) != len(names):
            raise ValueError("Track names must have distinct slugs")
        with new_directory(output) as run, tempfile.TemporaryDirectory() as scratch:
            for name in names:
                path = Path(bundle.extract(members[name], scratch))
                member_sha = hashlib.sha256(path.read_bytes()).hexdigest()
                stems = {stem: decode_stem(path, index) for stem, index in STEMS.items()}
                path.unlink()
                count = write_track(run, manifest, name, members[name], member_sha, stems)
                windows = manifest["tracks"][slug(name)]["windows"]
                if not count:
                    log(f"🟡 {name}: no usable window; skipped")
                else:
                    log(f"🟢 {name}: windows {windows}, {count} jobs")
            write_json(run / "manifest.json", manifest)
    return output.resolve()


def load_manifest(run: Path) -> dict:
    manifest = json.loads((run / "manifest.json").read_text())
    # Runs from the evidence scripts predate the kind field.
    if manifest.get("kind", MANIFEST_KIND) != MANIFEST_KIND or not isinstance(manifest.get("jobs"), dict):
        raise ValueError(f"Not a MUSDB benchmark run: {run}")
    return manifest


def rms(x) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0


def centered(x) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    return x - x.mean()


def best_lag(estimate, reference) -> tuple[int, float | None, float | None]:
    """Lag (samples) maximizing normalized cross-correlation; positive = estimate late.

    A silent estimate or reference has no defined correlation: it reports lag 0
    and null correlations, so a total dropout is scored rather than crashing.
    """
    scale = np.linalg.norm(estimate) * np.linalg.norm(reference)
    if scale == 0:
        return 0, None, None
    # Circular correlation equals the linear one at |lag| <= MAX_LAG once the
    # transform is at least max(len) + MAX_LAG long, so no 2 * len padding.
    n = max(len(estimate), len(reference)) + MAX_LAG
    size = 1 << (n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(estimate, size) * np.conj(np.fft.rfft(reference, size)), size)
    lags = np.r_[np.arange(0, MAX_LAG + 1), np.arange(-MAX_LAG, 0)]
    values = corr[lags % size]
    index = int(np.argmax(values))
    return int(lags[index]), float(values[index] / scale), float(corr[0] / scale)


def _reference_stems(run: Path, track: str, cache: dict) -> dict[str, np.ndarray]:
    if track not in cache:
        cache[track] = {s: np.load(run / "references" / track / f"{s}.npy", allow_pickle=False) for s in STEMS}
    return cache[track]


def sdr_db(reference: np.ndarray, estimate: np.ndarray) -> float | None:
    """Signal-to-distortion ratio of an aligned estimate; leakage and loss both count as distortion."""
    reference = np.asarray(reference, np.float64)
    error = np.sum((np.asarray(estimate, np.float64) - reference) ** 2)
    power = np.sum(reference ** 2)
    if not power:
        return None
    return float(10 * np.log10(power / max(error, power * 1e-30)))  # an exact estimate: 300 dB


def job_references(run: Path, job_name: str, meta: dict, pcm: np.ndarray, cache: dict) -> tuple[dict, np.ndarray, list]:
    """The job's audible reference stems and its centered mono input; quiet stems count as absent."""
    track, start, count = meta["track"], meta["start_sample"], meta["sample_count"]
    stems = _reference_stems(run, track, cache)
    full = np.sum([stems[s] for s in meta["stems"]], axis=0, dtype=np.float32)
    if not np.array_equal(full[start:start + count], pcm):
        raise ValueError(f"{job_name}: references do not reproduce the job PCM")
    refs = {s: centered(stems[s][start:start + count].mean(axis=1)) for s in meta["stems"]}
    mono = centered(pcm.mean(axis=1, dtype=np.float32))
    floor = rms(mono) * 10 ** (PRESENT_DB / 20)
    quiet = sorted(s for s, r in refs.items() if rms(r) <= floor)
    return {s: r for s, r in refs.items() if rms(r) > floor}, mono, quiet


def score_target(refs: dict, mono: np.ndarray, estimate: np.ndarray, expected: str, start: int, count: int) -> dict:
    """Score one centered [target, residual] estimate against the expected stem, lag-aligned."""
    entry = {"expected_stem": expected, "target_over_input_rms": rms(estimate[:, 0]) / rms(mono),
             "gains": _gains(refs, estimate)}
    if expected in refs:
        lag, peak, zero = best_lag(estimate[:, 0], refs[expected])
        entry["timing"] = {"best_lag_samples": lag, "best_lag_ms": lag * 1000 / SAMPLE_RATE,
                           "normalized_correlation_best": peak, "normalized_correlation_zero": zero}
        # estimate[t] ~ reference[t - lag]: align, trimming the non-overlapping edge.
        est = estimate[lag:] if lag > 0 else estimate[:count + lag]
        aligned = {k: (v[:count - lag] if lag > 0 else v[-lag:]) for k, v in refs.items()}
        if lag:
            entry["gains_at_best_lag"] = _gains(aligned, est)
        entry["sdr_db"] = sdr_db(aligned[expected], est[:, 0])
        windows = []  # lag-aligned, so a constant model delay is not counted as dropout
        for offset in range(0, len(est) - WINDOW + 1, WINDOW):
            section = slice(offset, offset + WINDOW)
            if rms(aligned[expected][section]) > 0.01 * rms(aligned[expected]):
                gain = _gains({k: v[section] for k, v in aligned.items()}, est[section]).get(expected)
                windows.append({"start_sample": start + offset + max(lag, 0),
                                "target_gain": gain["target"] if gain else None})
        entry["windows"] = windows
    else:
        entry["absence_check"] = {"limit": ABSENT_LIMIT,
                                  "pass": entry["target_over_input_rms"] <= ABSENT_LIMIT}
    return entry


def score_job(run: Path, results: Path, job_name: str, meta: dict, cache: dict,
              expected_stems: dict[str, str] | None = None) -> dict:
    job_path = run / "jobs" / job_name / "job.json"
    report = validate_result(job_path, results / job_name)
    job, pcm = load_job(job_path)
    start, count = meta["start_sample"], meta["sample_count"]
    refs, mono, quiet = job_references(run, job_name, meta, pcm, cache)
    targets = {}
    for target, expected in (expected_stems or EXPECTED).items():
        directory = results / job_name
        for role in ("target", "residual"):
            # validate_result hashed these files; refuse ones replaced since then.
            if report["pairs"][target][role]["sha256"] != hashlib.sha256(
                    (directory / f"{target}-{role}.wav").read_bytes()).hexdigest():
                raise ValueError(f"{job_name}: {target}-{role}.wav changed after validation")
        estimate = np.column_stack([centered(read_wave(directory / f"{target}-{role}.wav"))
                                    for role in ("target", "residual")])
        targets[target] = {"prompt": job["targets"][target],
                           **score_target(refs, mono, estimate, expected, start, count)}
    return {"kind": SCORE_KIND, "job": job_name, **meta,
            "job_sha256": report["job_sha256"], "model": report["model"],
            "auxiliary_text_model": report.get("auxiliary_text_model"),
            "seed": job["seed"], "settings": job["settings"],
            "centering": "excerpt_mean", "input_rms": rms(mono), "quiet_stems": quiet,
            "present_db": PRESENT_DB, "targets": targets}


def summary_row(entry: dict) -> dict:
    return {"expected_gain_in_target": (entry["gains"].get(entry["expected_stem"]) or {}).get("target")
            if entry["gains"] else None,
            "target_over_input_rms": entry["target_over_input_rms"],
            "lag_ms": entry.get("timing", {}).get("best_lag_ms"),
            "expected_gain_at_lag": ((entry.get("gains_at_best_lag") or {})
                                     .get(entry["expected_stem"]) or {}).get("target"),
            "absent_pass": entry.get("absence_check", {}).get("pass"),
            "sdr_db": entry.get("sdr_db"),
            "weak_windows": sum(1 for w in entry.get("windows", []) if (w["target_gain"] or 0) < 0.5),
            "windows": len(entry.get("windows", []))}


def score(run: Path, results: Path, output: Path) -> dict:
    """Score every job in a run; write <job>.json and summary.json into a new directory."""
    refuse_existing(output)
    manifest = load_manifest(run)
    scores, summary, cache = {}, {"absent_limit": ABSENT_LIMIT, "jobs": {}}, {}
    for job_name, meta in sorted(manifest["jobs"].items()):
        scores[job_name] = score_job(run, results, job_name, meta, cache, target_stems(manifest))
        summary["jobs"][job_name] = {t: summary_row(e) for t, e in scores[job_name]["targets"].items()}
    with new_directory(output) as destination:
        for name, value in scores.items():
            write_json(destination / f"{name}.json", value)
        write_json(destination / "summary.json", summary)
    return summary


def summary_lines(summary: dict) -> list[str]:
    lines = []
    for name, rows in summary["jobs"].items():
        lines.append(name)
        for target, row in rows.items():
            gain = row["expected_gain_in_target"]
            lag = "-" if row["lag_ms"] is None else f"{row['lag_ms']:6.2f}ms"
            absent = "-" if row["absent_pass"] is None else row["absent_pass"]
            lines.append(f"  {target:15} gain {'-' if gain is None else f'{gain:6.3f}'}"
                         f"  ratio {row['target_over_input_rms']:6.3f}  lag {lag}"
                         f"  absent {absent}  weak {row['weak_windows']}/{row['windows']}")
    return lines


def compare_context(run: Path, results: Path) -> dict:
    """Compare 10 s (two windows), 20 s, and 30 s context on the same 20 s core region."""
    manifest = load_manifest(run)
    comparison = {}
    for track, info in manifest["tracks"].items():
        if info["windows"]["core"] is None:
            continue
        core, n = info["windows"]["core"] * SAMPLE_RATE, CORE_SECONDS * SAMPLE_RATE
        stems = {s: np.load(run / "references" / track / f"{s}.npy", allow_pickle=False)[core:core + n]
                 .mean(axis=1).astype(np.float64) for s in STEMS}
        refs = {s: v - v.mean() for s, v in stems.items()}

        def wave(job, target, role, offset):
            return read_wave(results / f"{track}-{job}" / f"{target}-{role}.wav")[offset:offset + n]

        rows = {}
        for target, stem in target_stems(manifest).items():
            configs = {}
            for label, pieces in {
                "10s": [("mix-ctx10a", 0), ("mix-ctx10b", 0)],
                "20s": [("mix", 0)],
                "30s": [("mix-ctx30", 5 * SAMPLE_RATE)],
            }.items():
                est = np.column_stack([np.concatenate([wave(j, target, r, o) for j, o in pieces])
                                       [:n].astype(np.float64) for r in ("target", "residual")])
                est -= est.mean(axis=0)
                gains = _gains(refs, est)
                configs[label] = {"expected_target_gain": gains[stem]["target"],
                                  "bleed": {k: v["target"] for k, v in gains.items() if k != stem}}
            rows[target] = configs
        comparison[track] = rows
    return comparison


ANALYSIS_KIND = "harmonic.musdb-wide-analysis.v1"
THRESHOLD_GRID = np.round(np.arange(0.02, 0.96, 0.02), 2)
UPSTREAM_THRESHOLD = 0.3
VOCAL_PROMPTS = ("vocals_man", "vocals_woman", "vocals_singing")


def auc(scores, labels) -> float | None:
    """Area under the ROC curve (Mann-Whitney); None when one class is missing."""
    s, y = np.asarray(scores, float), np.asarray(labels, bool)
    if not y.any() or y.all():
        return None
    ranks = np.argsort(np.argsort(np.r_[s[y], s[~y]])) + 1.0
    p, n = y.sum(), (~y).sum()
    return float((ranks[:p].sum() - p * (p + 1) / 2) / (p * n))


def threshold_sweep(scores, labels) -> dict:
    """The grid threshold with the best balanced accuracy, and the upstream 0.3 for comparison."""
    s, y = np.asarray(scores, float), np.asarray(labels, bool)

    def at(t):
        pred = s > t
        present = float(pred[y].mean()) if y.any() else None
        absent = float((~pred[~y]).mean()) if (~y).any() else None
        return {"threshold": float(t), "present_recall": present, "absent_recall": absent,
                "balanced_accuracy": None if None in (present, absent) else (present + absent) / 2}

    best = max((at(t) for t in THRESHOLD_GRID), key=lambda r: r["balanced_accuracy"] or -1)
    return {"best": best, "upstream_0.3": at(UPSTREAM_THRESHOLD)}


def presence_windows(run: Path, results: Path, groups: dict[str, str] | None = None) -> list[dict]:
    """One row per 1 s window, job, and target: the mean presence probability and ground truth.

    A stem counts as present in a window when it is part of the case input and its
    RMS is within 40 dB of the track's loudest stem second (`ACTIVE_DB`).
    """
    manifest = load_manifest(run)
    peaks, windows = {}, []
    for job_name, meta in sorted(manifest["jobs"].items()):
        track, start, count = meta["track"], meta["start_sample"], meta["sample_count"]
        if track not in peaks:
            stems = {s: np.load(run / "references" / track / f"{s}.npy", mmap_mode="r", allow_pickle=False)
                     for s in STEMS}
            n = min(len(v) for v in stems.values()) // SECOND
            levels = {s: np.sqrt(np.mean(np.square(np.asarray(v[:n * SECOND]).mean(axis=1).reshape(n, SECOND),
                                                   dtype=np.float64), axis=1)) for s, v in stems.items()}
            peaks[track] = (max(float(level.max()) for level in levels.values()), levels)
        peak, levels = peaks[track]
        report_path = results / job_name / "report.json"
        if not report_path.is_file():
            raise ValueError(f"{job_name}: no result report at {report_path}")
        report = json.loads(report_path.read_text())
        if report.get("job_sha256") != digest(run / "jobs" / job_name / "job.json"):
            raise ValueError(f"{job_name}: report is for a different job")
        if not validate_presence(report, count):
            raise ValueError(f"{job_name}: the result has no presence probabilities")
        for target, family in target_stems(manifest).items():
            presence = report["pairs"][target]["presence"]
            probabilities = presence_values(presence, count).astype(np.float64)
            frame = presence["frame_samples"]
            for offset in range(0, count - SECOND + 1, SECOND):
                second = (start + offset) // SECOND
                level = levels[family][second] if second < len(levels[family]) else 0.0
                present = family in meta["stems"] and 20 * np.log10(max(level, 1e-12) / peak) > ACTIVE_DB
                p = probabilities[offset // frame:offset // frame + SECOND // frame]
                windows.append({"job": job_name, "track": track, "case": meta["case"], "target": target,
                                "family": family, "present": bool(present),
                                "group": (groups or {}).get(track, "all"),
                                "mean_probability": float(p.mean()) if len(p) else 0.0})
    return windows


def presence_summary(windows: list[dict]) -> dict:
    summary = {}
    for target in dict.fromkeys(w["target"] for w in windows):
        rows = [w for w in windows if w["target"] == target]
        scores, labels = [w["mean_probability"] for w in rows], [w["present"] for w in rows]
        entry = {"windows": len(rows), "present": int(sum(labels)), "auc": auc(scores, labels),
                 **threshold_sweep(scores, labels), "by_group": {}, "by_track": {}}
        for key, field in (("by_group", "group"), ("by_track", "track")):
            for value in sorted({w[field] for w in rows}):
                sub = [w for w in rows if w[field] == value]
                entry[key][value] = {"auc": auc([w["mean_probability"] for w in sub], [w["present"] for w in sub]),
                                     "absent": sum(not w["present"] for w in sub), "windows": len(sub)}
        summary[target] = entry
    return summary


def _median(values):
    return float(np.median(values)) if values else None


def separation_summary(jobs: dict) -> dict:
    """Absent-target fill-in and present-target gains from a score-musdb summary."""
    names = list(dict.fromkeys(t for rows in jobs.values() for t in rows))
    absent, present = {t: [] for t in names}, {t: [] for t in names}
    for rows in jobs.values():
        for target, row in rows.items():
            if row["absent_pass"] is None:
                gain = row["expected_gain_at_lag"]
                if gain is None:
                    gain = row["expected_gain_in_target"]
                if gain is not None:
                    present[target].append(gain)
            else:
                absent[target].append((row["target_over_input_rms"], row["absent_pass"]))
    return {t: {"absent_targets": len(absent[t]),
                "absent_pass": sum(p for _, p in absent[t]),
                "absent_ratio_median": _median([r for r, _ in absent[t]]),
                "present_targets": len(present[t]),
                "present_gain_median": _median(present[t]),
                "present_gain_p10": float(np.percentile(present[t], 10)) if present[t] else None}
            for t in names}


def prompt_summary(manifest: dict, jobs: dict, groups: dict[str, str] | None = None) -> dict:
    """Median expected-stem gain of each vocal prompt on the 20 s mixes, by group."""
    prompts = {}
    for job_name, rows in jobs.items():
        meta = manifest["jobs"][job_name]
        if meta["case"] != "mix":
            continue
        group = (groups or {}).get(meta["track"], "all")
        for target in (t for t in VOCAL_PROMPTS if t in rows):
            prompts.setdefault(group, {}).setdefault(target, []).append(rows[target]["expected_gain_in_target"])
    return {g: {t: _median([v for v in values if v is not None]) for t, values in targets.items()}
            for g, targets in prompts.items()}


def context_summary(context: dict) -> dict:
    """Median gain of each context length, and how many tracks each wins, from musdb-context."""
    gains, best = {}, {}
    for rows in context.values():
        for target, configs in rows.items():
            for label, config in configs.items():
                gains.setdefault(target, {}).setdefault(label, []).append(config["expected_target_gain"])
            winner = max(configs, key=lambda k: configs[k]["expected_target_gain"])
            best.setdefault(target, {}).setdefault(winner, 0)
            best[target][winner] += 1
    return {t: {"median_gain": {k: float(np.median(v)) for k, v in labels.items()}, "best_count": best[t]}
            for t, labels in gains.items()}


def load_groups(selection: Path) -> dict[str, str]:
    """Track slug -> group reason from a selection file ({"reasons": {track name: reason}})."""
    reasons = json.loads(selection.read_text()).get("reasons")
    if not isinstance(reasons, dict):
        raise ValueError(f"{selection}: expected a 'reasons' object mapping track names to groups")
    return {slug(name): reason for name, reason in reasons.items()}


def analyze(run: Path, results: Path, scores: Path, *, context: Path | None = None,
            selection: Path | None = None) -> dict:
    """Presence AUC and thresholds, separation, vocal prompts, and (optionally) context over a scored run.

    `scores` is a score-musdb output directory, `context` a musdb-context file, and
    `selection` a file whose "reasons" assign tracks to groups (otherwise all are "all").
    """
    manifest = load_manifest(run)
    jobs = json.loads((scores / "summary.json").read_text())["jobs"]
    unknown = sorted(set(jobs) - set(manifest["jobs"]))
    if unknown:
        raise ValueError(f"Scores name jobs that are not in the run: {', '.join(unknown)}")
    groups = load_groups(selection) if selection else None
    analysis = {"kind": ANALYSIS_KIND,
                "presence": presence_summary(presence_windows(run, results, groups)),
                "separation": separation_summary(jobs),
                "vocal_prompts_by_group": prompt_summary(manifest, jobs, groups)}
    if context is not None:
        analysis["context"] = context_summary(json.loads(context.read_text()))
    return analysis


def _number(value, spec=".2f"):
    return "-" if value is None else format(value, spec)


def analysis_lines(analysis: dict) -> list[str]:
    lines = ["PRESENCE (1 s windows, mean span probability)"]
    for target, e in analysis["presence"].items():
        b, u = e["best"], e["upstream_0.3"]
        lines.append(f"  {target:15} AUC {_number(e['auc'], '.3f')}  best t={b['threshold']:.2f} "
                     f"present {_number(b['present_recall'])} absent {_number(b['absent_recall'])} | "
                     f"t=0.30 present {_number(u['present_recall'])} absent {_number(u['absent_recall'])}"
                     f"  ({e['present']}/{e['windows']} present)")
        worst = sorted((v["auc"], k) for k, v in e["by_track"].items() if v["auc"] is not None)[:2]
        if worst:
            lines.append(f"      worst tracks: {[(k, round(a, 3)) for a, k in worst]}")
    lines.append("SEPARATION")
    for target, s in analysis["separation"].items():
        lines.append(f"  {target:15} absent pass {s['absent_pass']}/{s['absent_targets']} (median ratio "
                     f"{_number(s['absent_ratio_median'])}) | present gain median "
                     f"{_number(s['present_gain_median'])} p10 {_number(s['present_gain_p10'])}")
    lines.append("VOCAL PROMPTS (median expected gain, 20 s mixes)")
    for group, targets in sorted(analysis["vocal_prompts_by_group"].items()):
        lines.append(f"  {group:44} " + "  ".join(f"{t} {_number(v, '.3f')}" for t, v in targets.items()))
    if "context" in analysis:
        lines.append("CONTEXT (median expected gain on the common core; tracks where each is best)")
        for target, c in analysis["context"].items():
            lines.append(f"  {target:15} " + "  ".join(f"{k} {v:.3f}" for k, v in c["median_gain"].items())
                         + f"  best {c['best_count']}")
    return lines
