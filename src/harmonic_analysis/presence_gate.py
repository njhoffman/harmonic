"""Presence gate for SAM target/residual pairs (feature bundle schema 4).

SAM always returns audio for a prompt, so a target fills in with other
instruments where its sound is absent. The gate silences the target where the
prompt's presence stays below a validated threshold and moves that audio into
the residual, so the gated pair still adds up to the original pair.

Gate (``presence_hold_ramp_v1``):

1. A presence frame (40 ms) is open when any frame within HOLD_FRAMES of it,
   on either side, reaches the threshold. This opens the gate about 0.5 s early
   and holds it about 0.5 s after presence drops, so brief misses (about 7% of
   present vocal seconds) do not cut the vocal.
2. The open/closed state is expanded to samples and smoothed by two centered
   moving averages of RAMP_SAMPLES / 2 each, giving a 50 ms S-shaped ramp.

Thresholds are the wide-run MUSDB18 best cutoffs. The owner's listening
confirmed both (2026-12-03): neither prompt passed an absent target. Bass is not
gated because its presence fires on guitar.
"""

from __future__ import annotations

import hashlib

import numpy as np

from .sam_jobs import PRESENCE_FRAME_SAMPLES

GATE_KIND = "presence_hold_ramp_v1"
GATE_THRESHOLDS = {"singing voice": 0.36, "drums playing": 0.16}
HOLD_FRAMES = 13  # 0.52 s of 40 ms presence frames on each side.
RAMP_SAMPLES = 2400  # 50 ms at 48 kHz.


def gate_threshold(prompt: str) -> float | None:
    return GATE_THRESHOLDS.get(prompt)


def open_frames(probabilities: np.ndarray, threshold: float, hold: int = HOLD_FRAMES) -> np.ndarray:
    """uint8 per presence frame: 1 where any frame within `hold` frames reaches the threshold.

    The comparison is in float32, as the stored probabilities are, so the native
    reader reproduces it exactly.
    """
    values = np.asarray(probabilities, dtype=np.float32)
    above = (values >= np.float32(threshold)).astype(np.int64)
    if not len(above):
        return above.astype(np.uint8)
    padded = np.concatenate([np.zeros(hold, np.int64), above, np.zeros(hold, np.int64)])
    window = np.cumsum(np.concatenate([[0], padded]))
    counts = window[2 * hold + 1:] - window[:-(2 * hold + 1)]
    return (counts > 0).astype(np.uint8)


def open_frames_sha256(frames: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(frames, dtype=np.uint8).tobytes()).hexdigest()


def _centered_mean(values: np.ndarray, width: int) -> np.ndarray:
    left = width // 2
    padded = np.concatenate([np.full(left, values[0]), values, np.full(width - left - 1, values[-1])])
    totals = np.cumsum(np.concatenate([[0.0], padded]))
    return (totals[width:] - totals[:-width]) / width


def gain_curve(frames: np.ndarray, sample_count: int, ramp: int = RAMP_SAMPLES) -> np.ndarray:
    """Per-sample gain in [0, 1] from per-frame open states."""
    if sample_count <= 0:
        raise ValueError("Gate needs at least one sample")
    if len(frames) != -(-sample_count // PRESENCE_FRAME_SAMPLES):
        raise ValueError("Gate frames do not cover the samples")
    step = np.repeat(np.asarray(frames, dtype=np.float64), PRESENCE_FRAME_SAMPLES)[:sample_count]
    half = max(1, ramp // 2)
    return np.clip(_centered_mean(_centered_mean(step, half), half), 0.0, 1.0)


def gate_pair(target: np.ndarray, residual: np.ndarray, gain: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Gated target and a residual that takes back what the gate removed (float32)."""
    target64 = np.asarray(target, dtype=np.float64)
    gated = target64 * gain
    return gated.astype(np.float32), (np.asarray(residual, dtype=np.float64) + target64 - gated).astype(np.float32)


def gate_record(prompt: str, frames: np.ndarray) -> dict:
    return {"kind": GATE_KIND, "prompt": prompt, "threshold": GATE_THRESHOLDS[prompt],
            "hold_frames": HOLD_FRAMES, "ramp_samples": RAMP_SAMPLES, "frame_samples": PRESENCE_FRAME_SAMPLES,
            "open_frames": int(np.count_nonzero(frames)), "open_frames_sha256": open_frames_sha256(frames)}
