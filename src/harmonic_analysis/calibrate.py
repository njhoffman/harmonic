"""Measure the audio/picture offset from a recording of `harmonic-player --calibrate`.

The player flashes the window white and plays a short 2 kHz click from the same timeline
sample, every 8/7 s. A camera with a microphone (a phone at the desk) records both. Each
flash is timed where the frame brightness crosses halfway between dark and white,
interpolated between frames; each click where its band-passed envelope first reaches half
its peak. The lag of a click after its flash is what the player's offset must remove:
the offset to save is the applied one minus the median lag.

The camera's own audio/video alignment is part of what is measured: phones keep it within
about 10-20 ms, so the spread over many events, not one event, is the useful figure.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

# The pattern, as native/include/harmonic.hpp defines it (tests compare them).
FIRST_SECONDS = 0.5
PERIOD_SECONDS = 8 / 7
FLASH_SECONDS = 0.2
CLICK_SECONDS = 0.004
CLICK_HZ = 2000.0
MAX_OFFSET_MS = 2000.0

AUDIO_RATE = 48000
LUMA_SIZE = (32, 18)
CLICK_BAND = (1200.0, 3000.0)
SEARCH_SECONDS = 0.45       # a click is looked for this far either side of its flash
MIN_CONTRAST = 20.0         # 8-bit luma between dark and white frames
MIN_CLICK_SNR = 6.0         # click peak over the recording's median envelope
MIN_EVENTS = 5


class CalibrationError(ValueError):
    pass


def _tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise CalibrationError(f"{name} is not installed")
    return found


def _run(command: list[str]) -> bytes:
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip().splitlines()
        raise CalibrationError(f"{Path(command[0]).name} failed: {message[-1] if message else result.returncode}")
    return result.stdout


def probe(video: Path) -> dict:
    output = _run([_tool("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type,start_time",
                   "-of", "json", str(video)])
    streams = json.loads(output).get("streams", [])
    kinds = {stream.get("codec_type"): stream for stream in streams}
    if "video" not in kinds or "audio" not in kinds:
        raise CalibrationError(f"{video} needs both a video and an audio stream")
    return {kind: float(kinds[kind].get("start_time") or 0) for kind in ("video", "audio")}


def frame_times(video: Path) -> np.ndarray:
    output = _run([_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                   "frame=best_effort_timestamp_time", "-of", "csv=p=0", str(video)])
    times = [float(line.strip().rstrip(",")) for line in output.decode().splitlines()
             if line.strip().rstrip(",") not in ("", "N/A")]
    return np.asarray(times)


def frame_luma(video: Path) -> np.ndarray:
    """Mean 8-bit luma of every decoded frame, in decoding order (no frames dropped or repeated)."""
    width, height = LUMA_SIZE
    output = _run([_tool("ffmpeg"), "-v", "error", "-i", str(video), "-map", "0:v:0", "-fps_mode", "passthrough",
                   "-vf", f"scale={width}:{height}:flags=area,format=gray", "-f", "rawvideo", "-"])
    pixels = np.frombuffer(output, dtype=np.uint8)
    if pixels.size % (width * height):
        raise CalibrationError("decoded frames have an unexpected size")
    return pixels.reshape(-1, width * height).mean(axis=1)


def audio(video: Path) -> np.ndarray:
    output = _run([_tool("ffmpeg"), "-v", "error", "-i", str(video), "-map", "0:a:0", "-ac", "1",
                   "-ar", str(AUDIO_RATE), "-f", "f32le", "-"])
    return np.frombuffer(output, dtype="<f4").astype(np.float64)


def flash_onsets(times: np.ndarray, luma: np.ndarray) -> tuple[list[float], float]:
    """Times where brightness rises through halfway, and the dark-to-white contrast."""
    if len(times) != len(luma) or len(luma) < 3:
        raise CalibrationError("too few video frames")
    dark, white = np.percentile(luma, 5), np.percentile(luma, 95)
    contrast = float(white - dark)
    if contrast < MIN_CONTRAST:
        raise CalibrationError(f"no flashes found (brightness range {contrast:.1f} of 255); "
                               "fill the camera's view with the player window")
    level = (luma - dark) / contrast
    onsets: list[float] = []
    for index in range(1, len(level)):
        before, after = level[index - 1], level[index]
        if before < 0.5 <= after:
            when = times[index - 1] + (0.5 - before) / (after - before) * (times[index] - times[index - 1])
            # A flash lasts FLASH_SECONDS: a second rise inside one period is noise.
            if not onsets or when - onsets[-1] > PERIOD_SECONDS / 2:
                onsets.append(float(when))
    return onsets, contrast


def click_envelope(samples: np.ndarray) -> np.ndarray:
    spectrum = np.fft.rfft(samples)
    frequencies = np.fft.rfftfreq(len(samples), 1 / AUDIO_RATE)
    spectrum[(frequencies < CLICK_BAND[0]) | (frequencies > CLICK_BAND[1])] = 0
    analytic = np.fft.ifft(np.concatenate([spectrum, np.zeros(len(samples) - len(spectrum))]) * 2)
    return np.abs(analytic[:len(samples)])


def click_onset(envelope: np.ndarray, start: float, center: float, floor: float) -> float | None:
    """The first time the envelope reaches half of its peak near `center`, or None when it is too quiet."""
    first = max(0, int((center - SEARCH_SECONDS - start) * AUDIO_RATE))
    last = min(len(envelope), int((center + SEARCH_SECONDS - start) * AUDIO_RATE))
    if last - first < AUDIO_RATE * CLICK_SECONDS:
        return None
    window = envelope[first:last]
    peak = int(np.argmax(window))
    if window[peak] < MIN_CLICK_SNR * floor:
        return None
    half = window[peak] / 2
    index = peak
    while index > 0 and window[index - 1] >= half:
        index -= 1
    if index > 0:  # interpolate between the last sample below half and the first above it
        below, above = window[index - 1], window[index]
        fraction = (half - below) / (above - below) if above > below else 0.0
        position = index - 1 + fraction
    else:
        position = 0.0
    return start + (first + position) / AUDIO_RATE


def measure(times: np.ndarray, luma: np.ndarray, samples: np.ndarray, audio_start: float,
            applied_ms: float = 0.0) -> dict:
    flashes, contrast = flash_onsets(times, luma)
    envelope = click_envelope(samples)
    floor = float(np.median(envelope)) or 1e-12
    pairs = []
    for flash in flashes:
        click = click_onset(envelope, audio_start, flash, floor)
        if click is not None:
            pairs.append({"flash": round(flash, 6), "click": round(click, 6), "lag_ms": round((click - flash) * 1000, 3)})
    if len(pairs) < MIN_EVENTS:
        raise CalibrationError(f"only {len(pairs)} flash/click pairs found among {len(flashes)} flashes "
                               f"(need {MIN_EVENTS}); record longer, closer to the speakers, or louder")
    lags = np.array([pair["lag_ms"] for pair in pairs])
    median = float(np.median(lags))
    spread = float(1.4826 * np.median(np.abs(lags - median)))
    intervals = np.diff(times)
    suggested = applied_ms - median
    return {
        "kind": "harmonic.calibration-measurement.v1",
        "events": len(pairs),
        "flashes": len(flashes),
        "lag_ms": {"median": round(median, 2), "spread": round(spread, 2),
                   "p10": round(float(np.percentile(lags, 10)), 2), "p90": round(float(np.percentile(lags, 90)), 2)},
        "applied_offset_ms": applied_ms,
        "suggested_offset_ms": round(suggested, 1),
        "in_range": abs(suggested) <= MAX_OFFSET_MS,
        # The mean, not the median: containers round each timestamp (MKV to 1 ms).
        "video": {"frame_ms": round(float(np.mean(intervals)) * 1000, 3) if len(intervals) else None,
                  "frames": len(times), "contrast": round(contrast, 1)},
        "pairs": pairs,
    }


def analyze(video: Path, applied_ms: float = 0.0) -> dict:
    if not video.is_file():
        raise CalibrationError(f"no such file: {video}")
    starts = probe(video)
    times, luma = frame_times(video), frame_luma(video)
    if len(times) != len(luma):
        raise CalibrationError(f"{len(times)} frame times but {len(luma)} decoded frames")
    result = measure(times, luma, audio(video), starts["audio"], applied_ms)
    result["video"]["path"] = str(video)
    return result


def summary(result: dict) -> list[str]:
    lag = result["lag_ms"]
    late = "after" if lag["median"] >= 0 else "before"
    lines = [f"{result['events']} of {result['flashes']} flashes paired with clicks "
             f"(camera frames {result['video']['frame_ms']} ms)",
             f"Sound arrives {abs(lag['median']):.1f} ms {late} the picture "
             f"(spread {lag['spread']:.1f} ms, p10 {lag['p10']:.1f}, p90 {lag['p90']:.1f})",
             f"Offset {result['applied_offset_ms']:g} ms was applied; save {result['suggested_offset_ms']:g} ms"]
    if not result["in_range"]:
        lines.append(f"That is outside the player's +/-{MAX_OFFSET_MS:g} ms: check the recording")
    return lines


def run(arguments: argparse.Namespace) -> int:
    applied = arguments.applied_ms
    if not math.isfinite(applied) or abs(applied) > MAX_OFFSET_MS:
        print(f"harmonic calibrate: --applied-ms must be within +/-{MAX_OFFSET_MS:g}", file=sys.stderr)
        return 2
    try:
        result = analyze(arguments.video, applied)
    except CalibrationError as error:
        print(f"harmonic calibrate: {error}", file=sys.stderr)
        return 1
    if arguments.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    for line in summary(result):
        print(line)
    if result["in_range"]:
        print(f"Save it with: harmonic player --calibrate --offset-ms {result['suggested_offset_ms']:g} --save-offset")
    return 0
