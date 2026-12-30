"""Validate and score Stem Fission results on prepared MUSDB18 runs, and compare them with SAM Audio.

The worker (workers/stem_fission) separates the same job directories SAM Audio does. Its stems are
scored with the SAM benchmark's own target scoring: the same references, centering, lag alignment,
absent limit, windows and SDR, so the two engines' summaries line up row for row.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

from . import sam_musdb as musdb
from .sam_jobs import SAMPLE_RATE, digest, load_job, new_directory, read_wave, refuse_existing, write_json

RESULT_KIND = "harmonic.stem-fission-result.v1"
SCORE_KIND = "harmonic.stem-fission-musdb-score.v1"
COMPARE_KIND = "harmonic.separator-comparison.v1"
STEMS = ("vocals", "drums", "bass", "other")
# SAM targets compared with each Stem Fission stem; SAM has no target for "other".
SAM_TARGETS = {"vocals": ("vocals_singing", "vocals_man", "vocals_woman"), "drums": ("drums",), "bass": ("bass",)}


def validate_result(job_path: Path, result_dir: Path) -> dict:
    """The result's report, after checking it against its job and its stem files."""
    job_path = job_path.resolve()
    if job_path.is_dir():
        job_path /= "job.json"
    job, _ = load_job(job_path)
    try:
        report = json.loads((result_dir / "report.json").read_text())
        if report["schema_version"] != 1 or report["kind"] != RESULT_KIND:
            raise ValueError("unsupported result schema")
        if report["job_sha256"] != digest(job_path) or report["source"] != job["source"]:
            raise ValueError("job/source checksum identity mismatch")
        for key in ("start_sample", "sample_count"):
            if report[key] != job[key]:
                raise ValueError(f"mismatched {key}")
        if report["sample_rate"] != SAMPLE_RATE or report["channels"] != 1:
            raise ValueError("invalid output timebase/channels")
        if set(report["stems"]) != set(STEMS):
            raise ValueError(f"expected stems {', '.join(STEMS)}")
        for name, record in report["stems"].items():
            path = result_dir / f"{name}.wav"
            if record["file"] != path.name or record["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
                raise ValueError(f"{name}: file or checksum mismatch")
            if len(read_wave(path)) != job["sample_count"]:
                raise ValueError(f"{name}: sample count mismatch")
        return report
    except (KeyError, TypeError, AttributeError, OSError, ValueError) as error:
        raise ValueError(f"Invalid Stem Fission result {result_dir}: {error}") from error


def score_job(run: Path, results: Path, job_name: str, meta: dict, cache: dict) -> dict:
    job_path = run / "jobs" / job_name / "job.json"
    report = validate_result(job_path, results / job_name)
    _, pcm = load_job(job_path)
    start, count = meta["start_sample"], meta["sample_count"]
    refs, mono, quiet = musdb.job_references(run, job_name, meta, pcm, cache)
    raw = pcm.mean(axis=1, dtype=np.float32)
    targets = {}
    for stem in STEMS:
        target = read_wave(results / job_name / f"{stem}.wav")
        estimate = np.column_stack([musdb.centered(target), musdb.centered(raw - target)])
        targets[stem] = musdb.score_target(refs, mono, estimate, stem, start, count)
    return {"kind": SCORE_KIND, "job": job_name, **meta, "job_sha256": report["job_sha256"],
            "model": report["model"], "settings": report["settings"], "runtime": report["runtime"],
            "centering": "excerpt_mean", "input_rms": musdb.rms(mono), "quiet_stems": quiet,
            "present_db": musdb.PRESENT_DB, "targets": targets}


def score(run: Path, results: Path, output: Path, *, log=print) -> dict:
    """Score every job in a run; write <job>.json and summary.json into a new directory."""
    refuse_existing(output)
    manifest = musdb.load_manifest(run)
    missing = [name for name in manifest["jobs"] if not (results / name / "report.json").is_file()]
    if missing:
        raise ValueError(f"{len(missing)} of {len(manifest['jobs'])} jobs have no result yet, e.g. {missing[0]}")
    scores, summary, cache = {}, {"absent_limit": musdb.ABSENT_LIMIT, "jobs": {}}, {}
    for index, (job_name, meta) in enumerate(sorted(manifest["jobs"].items()), 1):
        scores[job_name] = score_job(run, results, job_name, meta, cache)
        summary["jobs"][job_name] = {t: musdb.summary_row(e) for t, e in scores[job_name]["targets"].items()}
        if index % 20 == 0:
            log(f"Scored {index} of {len(manifest['jobs'])} jobs")
    with new_directory(output) as destination:
        for name, value in scores.items():
            write_json(destination / f"{name}.json", value)
        write_json(destination / "summary.json", summary)
    return summary


def _median(values):
    values = [v for v in values if v is not None]
    return float(np.median(values)) if values else None


def stem_rows(summary: dict, stem: str, targets: tuple[str, ...], case: str | None = None) -> dict:
    """One engine's figures for a stem: present-target gain and SDR, absent-target fill-in."""
    present, absent, sdr = [], [], []
    for job_name, rows in summary["jobs"].items():
        if case is not None and not job_name.endswith(f"-{case}"):
            continue
        for target in targets:
            if (row := rows.get(target)) is None:
                continue
            if row["absent_pass"] is None:
                gain = row["expected_gain_at_lag"] if row["expected_gain_at_lag"] is not None \
                    else row["expected_gain_in_target"]
                present.append(gain)
                sdr.append(row.get("sdr_db"))
            else:
                absent.append((row["target_over_input_rms"], row["absent_pass"]))
    return {"present_targets": len(present), "present_gain_median": _median(present),
            "sdr_median_db": _median(sdr),
            "sdr_p10_db": float(np.percentile([v for v in sdr if v is not None], 10))
            if any(v is not None for v in sdr) else None,
            "absent_targets": len(absent), "absent_pass": sum(p for _, p in absent),
            "absent_ratio_median": _median([r for r, _ in absent])}


def compare(sam_summary: dict, stem_fission_summary: dict) -> dict:
    """Stem by stem: each SAM prompt and Stem Fission over the jobs both engines scored."""
    common = sorted(set(sam_summary["jobs"]) & set(stem_fission_summary["jobs"]))
    if not common:
        raise ValueError("the two summaries share no jobs")
    sam = {"jobs": {name: sam_summary["jobs"][name] for name in common}}
    fission = {"jobs": {name: stem_fission_summary["jobs"][name] for name in common}}
    stems = {}
    for stem, prompts in SAM_TARGETS.items():
        stems[stem] = {"stem_fission": stem_rows(fission, stem, (stem,)),
                       **{f"sam:{prompt}": stem_rows(sam, stem, (prompt,)) for prompt in prompts}}
    stems["other"] = {"stem_fission": stem_rows(fission, "other", ("other",))}
    return {"kind": COMPARE_KIND, "jobs": len(common), "absent_limit": musdb.ABSENT_LIMIT, "stems": stems}


def _fmt(value, spec):
    return "-" if value is None else format(value, spec)


def compare_lines(comparison: dict) -> list[str]:
    lines = [f"{comparison['jobs']} jobs; absent target passes at output/input RMS <= {comparison['absent_limit']}",
             f"{'stem':7} {'engine':22} {'present':>7} {'gain':>6} {'SDR dB':>7} {'p10':>6}"
             f"   {'absent':>6} {'pass':>5} {'ratio':>6}"]
    for stem, engines in comparison["stems"].items():
        for engine, row in engines.items():
            lines.append(f"{stem:7} {engine:22} {row['present_targets']:7d} {_fmt(row['present_gain_median'], '6.3f')}"
                         f" {_fmt(row['sdr_median_db'], '7.2f')} {_fmt(row['sdr_p10_db'], '6.2f')}"
                         f"   {row['absent_targets']:6d} {row['absent_pass']:5d}"
                         f" {_fmt(row['absent_ratio_median'], '6.3f')}")
    return lines


def run(arguments: argparse.Namespace) -> int:
    try:
        if arguments.command == "score-musdb":
            summary = score(arguments.run, arguments.results, arguments.output,
                            log=lambda message: print(message, file=sys.stderr, flush=True))
            print("\n".join(musdb.summary_lines(summary)))
            print(f"🟢 Saved {len(summary['jobs'])} job scores and summary.json in {arguments.output}")
            return 0
        comparison = compare(json.loads((arguments.sam_scores / "summary.json").read_text()),
                             json.loads((arguments.stem_fission_scores / "summary.json").read_text()))
        if arguments.output:
            refuse_existing(arguments.output)
            write_json(arguments.output, comparison)
        print(json.dumps(comparison, indent=2) if arguments.json else "\n".join(compare_lines(comparison)))
        return 0
    except (OSError, ValueError) as error:
        print(f"harmonic stem-fission: {error}", file=sys.stderr)
        return 1
