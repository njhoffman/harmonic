"""Separate prepared excerpt jobs into vocals, drums, bass and other with Meta's Stem Fission.

Runs in its own environment (workers/stem_fission). Reads the same job directories as the SAM
worker (job.json and input.npy) and writes one result directory per job: a 48 kHz mono float32
WAV per stem and a report.json. A job whose report exists is skipped, so an interrupted run
resumes; results of another model, other settings or a changed job are refused, not reused. A job
is written to a hidden partial directory and renamed when complete.

On a GPU the encoder runs over every chunk of a job first, then leaves VRAM for the separator,
so v1-Small fits the 3 GB a 4 GB desktop card has free.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from harmonic_analysis import __version__  # noqa: E402
from harmonic_analysis.sam_jobs import SAMPLE_RATE, digest, load_job, save_wave  # noqa: E402

RESULT_KIND = "harmonic.stem-fission-result.v1"
MODEL_ID = "facebook/stem-fission"
CODE_REVISION = "68b464ecb92f6d6b60747e52a46279b77e401db5"
CHANNEL_REDUCTION = "arithmetic_mean_to_mono; no_gain_normalization"
DEFAULT_WEIGHTS = ROOT / "data" / "models" / "stem-fission"
PACKAGES = ("torch", "torchaudio", "torchcodec", "stem-fission", "numpy")
DTYPES = ("fp16", "bf16", "fp32")

# separate(stereo [samples, 2] float32 at 48 kHz) -> {stem: stereo [samples, 2]}
Separate = Callable[[np.ndarray], dict]


def versions() -> dict:
    result = {}
    for package in PACKAGES:
        try:
            result[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            result[package] = None
    return result


def sha256_file(path: Path) -> str:
    digest_ = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1 << 22):
            digest_.update(block)
    return digest_.hexdigest()


def job_dirs(paths: list[Path]) -> list[Path]:
    """Job directories: each path is one, or a directory of them (a prepared run's jobs/)."""
    found = []
    for path in paths:
        path = path.resolve()
        if (path / "job.json").is_file():
            found.append(path)
        elif path.is_dir() and (children := sorted(p for p in path.iterdir() if (p / "job.json").is_file())):
            found.extend(children)
        else:
            raise SystemExit(f"{path}: not a job directory or a directory of jobs")
    if len({p.name for p in found}) != len(found):
        raise SystemExit("job directory names must be distinct")
    return found


class Engine:
    """A loaded Stem Fission model; two passes per job on a GPU."""

    def __init__(self, model: str, dtype: str, device: str, quality: str | None, weights_dir: Path):
        import torch
        from stem_fission.models import MODELS
        from stem_fission.pipeline import StemSeparator

        self.torch = torch
        self.device = torch.device(device)
        spec = MODELS[model]
        files = weight_files(model)
        missing = [name for name in files if not (weights_dir / name).is_file()]
        if missing:
            raise SystemExit(f"weights missing from {weights_dir}: {', '.join(missing)} (just stem-fission-weights)")
        torch_dtype = {"fp16": torch.float16, "bf16": torch.bfloat16, "fp32": torch.float32}[dtype]
        self.separator = StemSeparator.from_pretrained(model, quality=quality, device="cpu", dtype=torch_dtype,
                                                       weights_dir=weights_dir)
        self.two_pass = self.device.type == "cuda"
        if not self.two_pass:
            self.separator.encoder.to(self.device)
            for module in self.separator.separators.values():
                module.to(self.device)
        self.provenance = {"id": MODEL_ID, "name": model, "code_revision": CODE_REVISION,
                           "weights_sha256": {name: sha256_file(weights_dir / name) for name in files}}
        self.settings = {"dtype": dtype, "quality": quality or spec.default_quality,
                         "refinement_passes": self.separator.passes, "chunk_overlap": self.separator.overlap,
                         "two_pass": self.two_pass, "device": str(self.device)}

    def device_name(self) -> str:
        torch = self.torch
        return torch.cuda.get_device_name(self.device) if self.device.type == "cuda" else "cpu"

    def __call__(self, stereo: np.ndarray) -> dict:
        torch = self.torch
        mix = torch.from_numpy(np.ascontiguousarray(stereo.T, dtype=np.float32))
        with torch.inference_mode():
            if not self.two_pass:
                stems = self.separator.separate(mix, SAMPLE_RATE)
            else:
                stems = self._two_pass(mix)
        return {name: audio.float().numpy().T for name, audio in stems.items()}

    def _two_pass(self, mix):
        """Encoder over every chunk, then the separators alone, in the pipeline's own chunk order."""
        import torch.nn.functional as F
        from stem_fission.pipeline import CHUNK_LENGTH

        torch, separator, gpu = self.torch, self.separator, self.device
        features = []
        names = sum(len(stems) for stems in separator.separators)

        def encode(chunk):
            features.append(separator.encoder(chunk.unsqueeze(0).to(gpu)).cpu())
            return torch.zeros(names, *chunk.shape, device=chunk.device)

        def separate(chunk):
            samples = chunk.shape[-1]
            batch = chunk.unsqueeze(0).to(gpu)
            mode = "reflect" if separator.extend_edges and samples > CHUNK_LENGTH // 2 else "constant"
            batch = F.pad(batch, (0, CHUNK_LENGTH - samples), mode=mode)
            encoded = features.pop(0).to(gpu)
            estimates = [module(batch, encoded, separator.passes) for module in separator.separators.values()]
            return torch.cat(estimates, dim=1)[0, ..., :samples].float().cpu()

        try:
            separator.encoder.to(gpu)
            separator._separate_chunk = encode
            separator.separate(mix, SAMPLE_RATE)
            separator.encoder.to("cpu")
            torch.cuda.empty_cache()
            for module in separator.separators.values():
                module.to(gpu)
            separator._separate_chunk = separate
            return separator.separate(mix, SAMPLE_RATE)
        finally:
            del separator._separate_chunk
            for module in separator.separators.values():
                module.to("cpu")
            torch.cuda.empty_cache()

    def peak_vram(self) -> int | None:
        if self.device.type != "cuda":
            return None
        peak = self.torch.cuda.max_memory_allocated(self.device)
        self.torch.cuda.reset_peak_memory_stats(self.device)
        return peak


def run_job(job_dir: Path, output: Path, separate: Separate, *, provenance: dict, settings: dict,
            runtime: dict, peak_vram: Callable[[], int | None] = lambda: None) -> Path:
    """Separate one job into output/<job name>; the report is written last."""
    job_path = job_dir / "job.json"
    job, pcm = load_job(job_path)
    final = output / job_dir.name
    partial = output / f".{job_dir.name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    started = time.monotonic()
    stems = separate(pcm)
    elapsed = time.monotonic() - started
    records = {}
    for name, stereo in stems.items():
        if stereo.shape != pcm.shape or not np.isfinite(stereo).all():
            raise ValueError(f"{job_dir.name}: {name} has shape {stereo.shape} or non-finite samples")
        mono = stereo.mean(axis=1, dtype=np.float32)
        save_wave(partial / f"{name}.wav", mono)
        records[name] = {"file": f"{name}.wav", "sha256": sha256_file(partial / f"{name}.wav"),
                         "samples": len(mono)}
    report = {"schema_version": 1, "kind": RESULT_KIND, "app_version": __version__,
              "job_sha256": digest(job_path), "source": job["source"],
              "start_sample": job["start_sample"], "sample_count": job["sample_count"],
              "sample_rate": SAMPLE_RATE, "channels": 1, "channel_reduction": CHANNEL_REDUCTION,
              "model": provenance, "settings": settings, "stems": records,
              "runtime": {**runtime, "seconds": round(elapsed, 3),
                          "real_time_factor": round(elapsed / (len(pcm) / SAMPLE_RATE), 4),
                          "peak_vram_bytes": peak_vram()}}
    (partial / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if final.exists():
        shutil.rmtree(final)
    os.replace(partial, final)
    return final


def check_finished(job_dir: Path, result: Path, provenance: dict, settings: dict) -> None:
    """Refuse a finished result that this run would not reproduce; where it ran does not matter."""
    def comparable(values: dict) -> dict:
        return {key: value for key, value in values.items() if key not in ("device", "two_pass")}

    try:
        report = json.loads((result / "report.json").read_text())
        changed = [name for name, same in (
            ("job", report["job_sha256"] == digest(job_dir / "job.json")),
            ("model", report["model"] == provenance),
            ("settings", comparable(report["settings"]) == comparable(settings))) if not same]
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise ValueError(f"{result}: unreadable report ({error!r}); move it away to separate the job again") from error
    if changed:
        raise ValueError(f"{result} was made with a different {' and '.join(changed)}; use another output directory")


def run(jobs: list[Path], output: Path, separate: Separate, *, provenance: dict, settings: dict,
        runtime: dict, peak_vram: Callable[[], int | None] = lambda: None,
        log=lambda message: print(message, flush=True)) -> dict:
    """Run every job that has no report yet; returns counts of done, skipped and total."""
    output.mkdir(parents=True, exist_ok=True)
    pending = []
    for job in jobs:
        if (output / job.name / "report.json").is_file():
            check_finished(job, output / job.name, provenance, settings)
        else:
            pending.append(job)
    skipped = len(jobs) - len(pending)
    if skipped:
        log(f"Resuming: {skipped} of {len(jobs)} jobs already have results")
    started = time.monotonic()
    for index, job in enumerate(pending, 1):
        result = run_job(job, output, separate, provenance=provenance, settings=settings, runtime=runtime,
                         peak_vram=peak_vram)
        report = json.loads((result / "report.json").read_text())
        rate = (time.monotonic() - started) / index
        log(f"[{skipped + index}/{len(jobs)}] {job.name}: {report['runtime']['seconds']:.1f} s"
            f" ({report['runtime']['real_time_factor']:.2f}x audio), about {rate * (len(pending) - index) / 60:.0f} min left")
    return {"done": len(pending), "skipped": skipped, "total": len(jobs)}


def weight_files(model: str) -> list[str]:
    from stem_fission.models import MODELS
    spec = MODELS[model]
    return [spec.encoder_weights, *spec.separator_weights.values()]


def download_weights(model: str, weights_dir: Path, *, attempts: int = 5) -> int:
    """Fetch a model's weight files, resuming partial downloads; each name ends in its SHA-256 prefix."""
    import urllib.request
    from stem_fission.models import WEIGHTS_URL

    weights_dir.mkdir(parents=True, exist_ok=True)
    for name in weight_files(model):
        path, partial = weights_dir / name, weights_dir / f"{name}.partial"
        prefix = name.rsplit("-", 1)[1].removesuffix(".pt")
        if path.is_file():
            print(f"{name}: present")
            continue
        for attempt in range(1, attempts + 1):
            offset = partial.stat().st_size if partial.exists() else 0
            if offset and sha256_file(partial).startswith(prefix):
                break  # complete, but stopped before the rename; asking for more would answer 416
            request = urllib.request.Request(f"{WEIGHTS_URL}/{name}", headers={"Range": f"bytes={offset}-"})
            try:
                with urllib.request.urlopen(request, timeout=60) as response, partial.open("ab") as handle:
                    if offset and response.status != 206:
                        handle.truncate(0)
                    expected, received = response.headers.get("Content-Length"), 0
                    while block := response.read(1 << 20):
                        handle.write(block)
                        received += len(block)
                # A dropped connection ends the reads without an error: keep the part and resume it.
                if expected is not None and received < int(expected):
                    raise OSError(f"connection closed after {received} of {expected} bytes")
                break
            except OSError as error:
                print(f"{name}: {error}; retry {attempt} of {attempts}", file=sys.stderr)
        else:
            return 1
        if not sha256_file(partial).startswith(prefix):
            partial.unlink()
            print(f"{name}: checksum mismatch, removed", file=sys.stderr)
            return 1
        os.replace(partial, path)
        print(f"{name}: {path.stat().st_size / 2**30:.2f} GiB, checksum OK")
    return 0


def doctor(weights_dir: Path) -> int:
    print(json.dumps({"versions": versions(), "weights_dir": str(weights_dir),
                      "weights": sorted(p.name for p in weights_dir.glob("*.pt")) if weights_dir.is_dir() else []},
                     indent=2))
    try:
        import torch
    except ImportError:
        print("torch is not installed: run just stem-fission-sync", file=sys.stderr)
        return 1
    if not torch.cuda.is_available():
        print("No CUDA device: --device=cpu works, about 16x slower than real time", file=sys.stderr)
        return 1
    free, total = torch.cuda.mem_get_info()
    print(f"{torch.cuda.get_device_name(0)} (sm_{''.join(map(str, torch.cuda.get_device_capability(0)))}), "
          f"{free / 2**30:.2f} of {total / 2**30:.2f} GiB free")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("doctor", help="Report versions, weights and the CUDA device")
    check.add_argument("--weights-dir", type=Path, default=DEFAULT_WEIGHTS)
    fetch = commands.add_parser("weights", help="Download a model's weights, resuming a partial download")
    fetch.add_argument("--model", default="v1-Small", choices=("v1-Small", "v1-Large"))
    fetch.add_argument("--weights-dir", type=Path, default=DEFAULT_WEIGHTS)
    runner = commands.add_parser("run", help="Separate jobs; resumes into an existing output directory")
    runner.add_argument("jobs", type=Path, nargs="+", help="job directories, or directories of them")
    runner.add_argument("--output", type=Path, required=True)
    runner.add_argument("--model", default="v1-Small", choices=("v1-Small", "v1-Large"))
    runner.add_argument("--dtype", default="fp16", choices=DTYPES)
    runner.add_argument("--quality", choices=("medium", "high", "highest"))
    runner.add_argument("--device", default="cuda")
    runner.add_argument("--weights-dir", type=Path, default=DEFAULT_WEIGHTS)
    args = parser.parse_args()
    if args.command == "doctor":
        return doctor(args.weights_dir)
    if args.command == "weights":
        return download_weights(args.model, args.weights_dir)
    jobs = job_dirs(args.jobs)
    engine = Engine(args.model, args.dtype, args.device, args.quality, args.weights_dir)
    runtime = {"device_name": engine.device_name(), "versions": versions()}
    try:
        counts = run(jobs, args.output.resolve(), engine, provenance=engine.provenance, settings=engine.settings,
                     runtime=runtime, peak_vram=engine.peak_vram)
    except ValueError as error:
        print(f"stem-fission: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Paused: run the same command again to resume", file=sys.stderr)
        return 130
    print(f"Separated {counts['done']} jobs ({counts['skipped']} already done) into {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
