"""Per-preset GPU cost on this computer, measured headless, and the budget tiers it sets.

`budget` feeds preset paths to `harmonic-projectm-check --batch` (one fresh projectM engine per
preset, an offscreen 1920x1080 context on the real GPU) and appends one record per preset to a
JSON-lines cache. A record is keyed by the preset's SHA-256, the GL renderer, the size and the
projectM revision, so a rerun measures only what is missing: stopping a run (Ctrl-C, or a kill)
and starting it again resumes it. A preset that crashes or hangs the checker is recorded as
such and the checker restarts.

A preset's cost is the larger of its GPU p95 (timer queries) and CPU p95 (the render call): the
player overlaps the two, so the slower one sets the frame rate. Tiers, for a 60 Hz frame of
16.7 ms shared with the graphs, the backdrop and the compositor:

- fits: cost <= 8 ms
- heavy: cost <= 14 ms (preset-only view)
- over: anything slower
- failed: unreadable, failed to load or render, crashed or hung

A preset whose last measured frame is dark or uniform is flagged `blank` and tiered by its
cost: many presets fade in over several seconds, longer than the 2 s measured.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import random
import signal
import subprocess
import sys
import threading
import time

from .terminal import Progress

KIND = "harmonic.preset-gpu.v1"
MEASURE_VERSION = 1
FITS_MS = 8.0
HEAVY_MS = 14.0
STOP_ABOVE_MS = 2 * HEAVY_MS     # a preset whose median is this slow is measured no further
WIDTH, HEIGHT = 1920, 1080
FRAMES = 120                     # 30 warm-up frames, then 90 measured (1.5 s of timeline)
START_SECONDS = 60.0             # Billie Jean's verse: drums, bass and voice
PRESET_TIMEOUT_SECONDS = 60
DEFAULT_ROOT = Path("~/.projectM/presets").expanduser()
DEFAULT_TEXTURES = Path("~/.projectM/textures").expanduser()
DEFAULT_BUNDLE = Path("data/analysis/billie-jean")
TIERS = ("fits", "heavy", "over", "failed")


def cache_path() -> Path:
    base = os.environ.get("XDG_CACHE_HOME", "")
    root = Path(base) if base and Path(base).is_absolute() else Path.home() / ".cache"
    return root / "harmonic" / "preset-gpu.jsonl"


def checker_binary() -> Path:
    if os.environ.get("HARMONIC_PROJECTM_CHECK"):
        return Path(os.environ["HARMONIC_PROJECTM_CHECK"])
    return Path(__file__).resolve().parents[2] / "build" / "harmonic-projectm-check"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cost(record: dict) -> float | None:
    if record.get("status") not in ("ok", "blank"):  # "blank": a status of the first records, now a flag
        return None
    values = [record.get(kind, {}).get("p95") for kind in ("gpu_ms", "cpu_ms")]
    values = [value for value in values if isinstance(value, (int, float))]
    return max(values) if values else None


def tier(record: dict) -> str:
    value = cost(record)
    if value is None:
        return "failed"
    return "fits" if value <= FITS_MS else "heavy" if value <= HEAVY_MS else "over"


def key(sha256: str, environment: dict) -> tuple:
    return (sha256, environment["gl_renderer"], environment["width"], environment["height"],
            environment["projectm_revision"], MEASURE_VERSION)


def load_cache(path: Path | None = None) -> dict[tuple, dict]:
    """The latest record for each key; unreadable lines (a run killed mid-write) are skipped."""
    path = path or cache_path()
    records: dict[tuple, dict] = {}
    if not path.exists():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
            if record.get("kind") == KIND and record.get("measure_version") == MEASURE_VERSION:
                record["tier"] = tier(record)  # recomputed, so a change of the tiers needs no remeasuring
                records[key(record["sha256"], record)] = record
        except (ValueError, KeyError, TypeError):
            continue
    return records


def latest_by_preset(records: dict[tuple, dict], width: int = WIDTH, height: int = HEIGHT) -> dict[str, dict]:
    """The newest record per preset SHA-256 at a size, whatever GPU or revision measured it."""
    found: dict[str, dict] = {}
    for record in records.values():
        if (record["width"], record["height"]) == (width, height):
            current = found.get(record["sha256"])
            if current is None or record.get("measured", "") >= current.get("measured", ""):
                found[record["sha256"]] = record
    return found


def find_presets(roots: list[Path]) -> list[Path]:
    presets = []
    for root in roots:
        if root.is_file():
            presets.append(root)
        elif root.is_dir():
            presets += sorted(path for path in root.rglob("*") if path.suffix.lower() == ".milk" and path.is_file())
        else:
            raise ValueError(f"No such preset or directory: {root}")
    return presets


class Checker:
    """One harmonic-projectm-check --batch process: a preset path in, one JSON line out."""

    def __init__(self, command: list[str]):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True, bufsize=1, start_new_session=True)
        self.lines: queue.Queue = queue.Queue()
        self.errors: list[str] = []
        self.timed_out = False
        threading.Thread(target=self._read, args=(self.process.stdout, self.lines), daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()
        header = self.next_line(PRESET_TIMEOUT_SECONDS)
        if header is None:
            self.stop()
            raise ValueError("The projectM checker did not start: " + (self.errors[-1] if self.errors else "no output"))
        self.header = json.loads(header)

    @staticmethod
    def _read(stream, lines: queue.Queue):
        for line in stream:
            lines.put(line)
        lines.put(None)

    def _drain(self):
        for line in self.process.stderr:
            self.errors.append(line.strip())

    def next_line(self, timeout: float) -> str | None:
        try:
            return self.lines.get(timeout=timeout)
        except queue.Empty:
            self.timed_out = True
            return None

    def measure(self, preset: Path) -> dict | None:
        """The checker's record, or None when it crashed or hung (it must then be restarted)."""
        try:
            self.process.stdin.write(str(preset) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError):
            return None
        line = self.next_line(PRESET_TIMEOUT_SECONDS)
        if line is None:
            return None
        return json.loads(line)

    def stop(self):
        if self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.process.wait()


def checker_command(bundle: Path, textures: list[Path]) -> list[str]:
    binary = checker_binary()
    if not binary.is_file():
        raise ValueError(f"No projectM checker at {binary}; build it with projectM (README: optional projectM)")
    command = [str(binary), str(bundle), "--batch", "--start", f"{START_SECONDS:g}", "--frames", str(FRAMES),
               "--width", str(WIDTH), "--height", str(HEIGHT), "--stop-above-ms", f"{STOP_ABOVE_MS:g}"]
    for texture in textures:
        command += ["--textures", str(texture)]
    return command


def budget(roots: list[Path], *, bundle: Path, textures: list[Path], sample: int | None = None, seed: int = 0,
           cache: Path | None = None, log=print) -> dict:
    """Measure every preset under the roots (or a fixed random sample) not yet in the cache."""
    cache = cache or cache_path()
    presets = find_presets(roots)
    if sample is not None and sample < len(presets):
        presets = sorted(random.Random(seed).sample(presets, sample))
    command = checker_command(bundle, textures)
    checker = Checker(command)
    environment = {name: checker.header[name] for name in ("gl_renderer", "width", "height", "projectm_revision")}
    records = load_cache(cache)
    todo, seen = [], set()
    for preset in presets:
        try:
            digest = sha256_file(preset)
        except OSError:
            digest = None
        if digest is None or digest not in seen:  # packs share presets; a copy's cost is the same
            todo.append((preset, digest))
            seen.add(digest)
    copies = len(presets) - len(todo)
    pending = [(preset, digest) for preset, digest in todo if digest is None or key(digest, environment) not in records]
    log(f"🔵 {len(presets)} presets{f' ({copies} copies of others)' if copies else ''}, "
        f"{len(todo) - len(pending)} already measured on "
        f"{environment['gl_renderer']} at {WIDTH}x{HEIGHT}; {len(pending)} to go. Ctrl-C pauses; rerun to resume.")
    cache.parent.mkdir(parents=True, exist_ok=True)
    counts = dict.fromkeys(TIERS, 0)
    measured, interrupted = 0, False
    started = time.monotonic()
    progress = Progress("Measuring preset GPU cost", len(pending)) if pending else None
    try:
        with cache.open("a+b") as tail:  # end a line cut off by a kill, or the next record joins it
            if tail.seek(0, os.SEEK_END):
                tail.seek(-1, os.SEEK_END)
                if tail.read(1) != b"\n":
                    tail.write(b"\n")
        with cache.open("a", encoding="utf-8") as output:
            for index, (preset, digest) in enumerate(pending):
                result = checker.measure(preset)
                if result is None:
                    # Not poll(): a crashed checker closes its output a moment before it can be reaped.
                    status = "hung" if checker.timed_out else "crashed"
                    result = {"preset": str(preset), "sha256": digest, "status": status,
                              "error": checker.errors[-1] if checker.errors else ""}
                    checker.stop()
                    checker = Checker(command)
                if not result.get("sha256"):
                    continue  # unreadable file: nothing to key it by
                record = {"kind": KIND, "measure_version": MEASURE_VERSION, **environment,
                          "harmonic_version": checker.header.get("harmonic_version"),
                          "start_seconds": checker.header.get("start_seconds"),
                          "measured": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **result}
                record["tier"] = tier(record)
                output.write(json.dumps(record) + "\n")
                output.flush()
                counts[record["tier"]] += 1
                measured += 1
                if progress:
                    progress.update(index + 1)
                    if not progress.color and (index + 1) % 100 == 0:
                        elapsed = time.monotonic() - started
                        left = elapsed / (index + 1) * (len(pending) - index - 1)
                        log(f"🔵 {index + 1}/{len(pending)} measured, {elapsed / 60:.0f} min so far, "
                            f"about {left / 60:.0f} min left")
    except KeyboardInterrupt:
        interrupted = True
    finally:
        checker.stop()
        if progress:
            progress.finish(not interrupted)
    return {"presets": len(presets), "measured": measured, "remaining": len(pending) - measured,
            "interrupted": interrupted, "tiers": counts, "cache": str(cache), **environment}


def preset_tier(preset: Path, cache: Path | None = None) -> dict | None:
    """The newest 1920x1080 record for a preset file, or None when it was never measured."""
    try:
        digest = sha256_file(preset)
    except OSError:
        return None
    return latest_by_preset(load_cache(cache)).get(digest)


def listing(roots: list[Path], tiers: set[str], cache: Path | None = None) -> list[dict]:
    """Measured presets under the roots (all measured ones without roots), with tier and cost."""
    known = latest_by_preset(load_cache(cache))
    if roots:
        rows = []
        for preset in find_presets(roots):
            record = known.get(sha256_file(preset))
            if record is not None:
                rows.append({**record, "preset": str(preset)})
    else:
        rows = list(known.values())
    rows = [row for row in rows if row["tier"] in tiers]
    return sorted(rows, key=lambda row: (TIERS.index(row["tier"]), cost(row) or 0.0, row["preset"]))


def _pause(signum, frame):
    raise KeyboardInterrupt  # a kill pauses like Ctrl-C: the record being written is finished first


def run(arguments: argparse.Namespace) -> int:
    try:
        if arguments.command == "budget":
            signal.signal(signal.SIGTERM, _pause)
            roots = arguments.presets or [DEFAULT_ROOT]
            textures = arguments.textures or ([DEFAULT_TEXTURES] if DEFAULT_TEXTURES.is_dir() else [])
            summary = budget(roots, bundle=arguments.bundle, textures=textures, sample=arguments.sample,
                             seed=arguments.seed, log=lambda message: print(message, file=sys.stderr, flush=True))
            tiers = ", ".join(f"{count} {name}" for name, count in summary["tiers"].items())
            state = "🟡 Paused" if summary["interrupted"] else "🟢 Done"
            print(f"{state}: measured {summary['measured']} ({tiers}); {summary['remaining']} left · {summary['cache']}")
            return 130 if summary["interrupted"] else 0
        tiers = set(arguments.tier or ("fits", "heavy", "over", "failed"))
        rows = listing(arguments.presets or [], tiers)
        if arguments.json:
            print(json.dumps(rows, indent=2))
            return 0
        for row in rows:
            value = cost(row)
            shown = f"{value:6.2f} ms" if value is not None else f"{row['status']:>9}"
            blank = row.get("blank") or row.get("status") == "blank"
            print(f"{row['tier']:6}  {shown}  {'blank ' if blank else ''}{row['preset']}")
        counts = {name: sum(1 for row in rows if row["tier"] == name) for name in TIERS if name in tiers}
        print(" · ".join(f"{count} {name}" for name, count in counts.items()), file=sys.stderr)
        return 0
    except (OSError, ValueError) as error:
        print(f"🔴 harmonic presets: {error}", file=sys.stderr)
        return 1
