"""Prepare and validate SAM excerpt/song jobs, stitch audio, and adapt source features."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

from .command import alias
from .analysis import SAMPLE_RATE, decode_audio, sha256_file
from .sam_jobs import DEFAULT_TARGETS, load_job, save_job, validate_result, write_json
from .terminal import Progress


def prepare(audio: Path, output: Path, *, start: float, duration: float,
            targets: dict[str, str], seed: int) -> Path:
    if not math.isfinite(start) or start < 0 or not math.isfinite(duration) or not 0 < duration <= 30:
        raise ValueError("Start must be nonnegative; duration must be between 0 and 30 seconds")
    if output.exists():
        raise ValueError(f"Output already exists: {output}; choose a new directory")
    audio = audio.resolve()
    with Progress("Decoding and identifying source"):
        source_hash = sha256_file(audio)
        samples = decode_audio(audio)
        if sha256_file(audio) != source_hash:
            raise ValueError("Source changed during preparation")
    first, count = round(start * SAMPLE_RATE), round(duration * SAMPLE_RATE)
    if count < 1 or first + count > len(samples):
        raise ValueError("The requested excerpt extends beyond the recording")
    with Progress("Saving portable SAM job"):
        return save_job(samples[first:first + count], output,
                        source={"path": str(audio), "sha256": source_hash,
                                "pcm_sha256": hashlib.sha256(samples.tobytes()).hexdigest(),
                                "sample_count": len(samples)},
                        start_sample=first, targets=targets, seed=seed)


# harmonic-sam is `harmonic sam` (its options are in cli_spec.py).
main = alias("sam")


def run(arguments: argparse.Namespace) -> int:
    try:
        if arguments.command in ("prepare", "prepare-song"):
            targets = dict(DEFAULT_TARGETS)
            if arguments.target:
                pairs = [item.split("=", 1) for item in arguments.target]
                if any(len(pair) != 2 for pair in pairs) or len({pair[0] for pair in pairs}) != len(pairs):
                    raise ValueError("Each target must be a distinct NAME=DESCRIPTION pair")
                targets = dict(pairs)
            if arguments.command == "prepare-song":
                from .sam_chunks import prepare_song
                path = prepare_song(arguments.audio, arguments.output, chunk_seconds=arguments.chunk_duration,
                                    overlap_seconds=arguments.overlap, targets=targets, seed=arguments.seed,
                                    text_revision=arguments.text_revision)
            else:
                path = prepare(arguments.audio, arguments.output, start=arguments.start,
                               duration=arguments.duration, targets=targets, seed=arguments.seed)
            print(f"🟢 Saved GPU-worker job: {path}")
        elif arguments.command == "prepare-vocal-benchmark":
            from .sam_benchmark import prepare_cases
            path = prepare_cases(arguments.vocal_stem, arguments.accompaniment_stem, arguments.output,
                                 start=arguments.start, duration=arguments.duration, prompt=arguments.prompt)
            print(f"🟢 Saved vocal benchmark jobs: {path}")
        elif arguments.command == "benchmark-vocals":
            from .sam_benchmark import score_case
            report = score_case(arguments.job, arguments.result, arguments.case,
                                vocal=arguments.vocal_stem, accompaniment=arguments.accompaniment_stem,
                                absent_limit=arguments.absent_limit)
            print(json.dumps(report, indent=2, allow_nan=False))
        elif arguments.command == "prepare-musdb":
            from .sam_musdb import prepare as prepare_musdb
            path = prepare_musdb(arguments.archive, arguments.tracks, arguments.output)
            print(f"🟢 Saved MUSDB benchmark run: {path}")
        elif arguments.command == "retarget-musdb":
            from .sam_musdb import parse_target, retarget
            targets = [parse_target(spec) for spec in arguments.target]
            path = retarget(arguments.run, arguments.output, targets, cases=arguments.case, log=lambda line: None)
            jobs = len(json.loads((path / "manifest.json").read_text())["jobs"])
            print(f"🟢 Saved {jobs} retargeted jobs ({len(targets)} targets): {path}")
        elif arguments.command == "score-musdb":
            from .sam_musdb import score, summary_lines
            summary = score(arguments.run, arguments.results, arguments.output)
            print("\n".join(summary_lines(summary)))
            print(f"🟢 Saved {len(summary['jobs'])} job scores and summary.json in {arguments.output}")
        elif arguments.command == "musdb-context":
            from .sam_musdb import compare_context
            if arguments.output.exists():
                raise ValueError(f"Refusing to overwrite {arguments.output}")
            comparison = compare_context(arguments.run, arguments.results)
            write_json(arguments.output, comparison)
            for track, rows in comparison.items():
                for target, configs in rows.items():
                    print(f"{track[:22]:22} {target:15}",
                          "  ".join(f"{k} {v['expected_target_gain']:.3f}" for k, v in configs.items()))
            print(f"🟢 Saved context comparison: {arguments.output}")
        elif arguments.command == "analyze-musdb":
            from .sam_musdb import analysis_lines, analyze
            if arguments.output.exists():
                raise ValueError(f"Refusing to overwrite {arguments.output}")
            analysis = analyze(arguments.run, arguments.results, arguments.scores,
                               context=arguments.context, selection=arguments.selection)
            write_json(arguments.output, analysis)
            print("\n".join(analysis_lines(analysis)))
            print(f"🟢 Saved MUSDB analysis: {arguments.output}")
        elif arguments.command == "overlap-bleed":
            from .sam_chunks import overlap_disagreement
            if arguments.output and arguments.output.exists():
                raise ValueError(f"Refusing to overwrite {arguments.output}")
            result = overlap_disagreement(arguments.plan, arguments.results, arguments.target)
            print(f"{result['target']} ({result['prompt']}), {result['chunk_seconds']:g}s chunks, "
                  f"{result['overlap_seconds']:g}s overlap, {len(result['overlaps'])} overlaps")
            for band, values in result["summary"].items():
                if values:
                    print(f"  {band:8} median {values['median']:.3f}  p90 {values['p90']:.3f}  max {values['max']:.3f}")
            worst = sorted(result["overlaps"], key=lambda row: -row["bass"])[:3]
            print("  largest bass steps at " + ", ".join(f"{row['song_seconds']:.0f}s ({row['bass']:.2f})" for row in worst))
            if arguments.output:
                write_json(arguments.output, result)
                print(f"🟢 Saved overlap disagreement: {arguments.output}")
        elif arguments.command == "inspect-song":
            from .sam_chunks import validate_plan
            plan = validate_plan(arguments.plan)
            print(json.dumps(plan, indent=2))
        elif arguments.command == "stitch":
            from .sam_chunks import stitch_song
            path = stitch_song(arguments.plan, arguments.results, arguments.output)
            print(f"🟢 Saved full-song separation: {path}")
        elif arguments.command == "validate-song":
            from .sam_chunks import validate_song_result
            report = validate_song_result(arguments.plan, arguments.result)
            print(f"🟢 Validated {len(report['pairs'])} full-song pairs and chunk provenance")
        elif arguments.command == "inspect":
            job, _ = load_job(arguments.job)
            print(json.dumps(job, indent=2))
        elif arguments.command == "features":
            from .source_features import build_source_bundle
            path = build_source_bundle(arguments.mix, arguments.job, arguments.result,
                                       arguments.output, audio=arguments.audio)
            print(f"🟢 Saved source feature bundle: {path}")
        else:
            report = validate_result(arguments.job, arguments.result)
            print(f"🟢 Validated {len(report['pairs'])} target/residual pairs at sample {report['start_sample']}")
        return 0
    except (OSError, ValueError) as error:
        print(f"🔴 harmonic-sam: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
