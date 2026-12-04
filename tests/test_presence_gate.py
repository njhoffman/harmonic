import unittest

import numpy as np

from harmonic_analysis.presence_gate import (GATE_THRESHOLDS, HOLD_FRAMES, RAMP_SAMPLES, gain_curve, gate_pair,
                                             gate_record, gate_threshold, open_frames)

F = 1920


class OpenFrameTests(unittest.TestCase):
    def test_hold_opens_the_same_number_of_frames_on_each_side(self):
        values = np.zeros(60, dtype=np.float32)
        values[30] = 0.5
        state = open_frames(values, 0.36)
        self.assertEqual(state.dtype, np.uint8)
        np.testing.assert_array_equal(np.flatnonzero(state), np.arange(30 - HOLD_FRAMES, 30 + HOLD_FRAMES + 1))

    def test_threshold_is_inclusive_in_float32_and_clipped_at_the_edges(self):
        values = np.array([np.float32(0.36), np.nextafter(np.float32(0.36), np.float32(0))], dtype=np.float32)
        self.assertEqual(open_frames(values, 0.36, hold=0).tolist(), [1, 0])
        self.assertEqual(open_frames(values, 0.36).tolist(), [1, 1])
        self.assertEqual(open_frames(np.zeros(5, np.float32), 0.16).tolist(), [0] * 5)
        self.assertEqual(open_frames(np.zeros(0, np.float32), 0.16).tolist(), [])

    def test_gap_shorter_than_twice_the_hold_stays_open(self):
        values = np.zeros(100, dtype=np.float32)
        values[[20, 20 + 2 * HOLD_FRAMES + 1]] = 1  # Gap of 2*HOLD frames: holds meet.
        values[[60, 60 + 2 * HOLD_FRAMES + 2]] = 1  # One frame more: a single closed frame.
        state = open_frames(values, 0.36)
        self.assertTrue(state[20:20 + 2 * HOLD_FRAMES + 2].all())
        self.assertEqual(np.flatnonzero(state[60:60 + 2 * HOLD_FRAMES + 3] == 0).tolist(), [HOLD_FRAMES + 1])


class GainTests(unittest.TestCase):
    def test_ramp_is_monotonic_symmetric_and_50_ms_wide(self):
        state = np.array([0] * 10 + [1] * 10, dtype=np.uint8)
        gain = gain_curve(state, len(state) * F)
        edge = 10 * F
        self.assertEqual(gain[edge - RAMP_SAMPLES // 2 - 1], 0)
        self.assertEqual(gain[edge + RAMP_SAMPLES // 2], 1)
        ramp = gain[edge - RAMP_SAMPLES // 2:edge + RAMP_SAMPLES // 2]
        self.assertTrue(np.all(np.diff(ramp) >= 0))
        self.assertAlmostEqual(gain[edge], 0.5, delta=0.01)  # Centered on the frame boundary (within a sample).
        self.assertTrue(((gain >= 0) & (gain <= 1)).all())

    def test_constant_state_gives_exact_unity_or_zero_and_short_tail(self):
        self.assertTrue(np.array_equal(gain_curve(np.ones(3, np.uint8), 2 * F + 7), np.ones(2 * F + 7)))
        self.assertTrue(np.array_equal(gain_curve(np.zeros(1, np.uint8), 5), np.zeros(5)))
        with self.assertRaisesRegex(ValueError, "do not cover"):
            gain_curve(np.ones(2, np.uint8), 2 * F + 1)
        with self.assertRaisesRegex(ValueError, "at least one sample"):
            gain_curve(np.ones(0, np.uint8), 0)

    def test_single_closed_frame_dips_without_reaching_zero(self):
        state = np.ones(21, np.uint8)
        state[10] = 0
        gain = gain_curve(state, len(state) * F)
        self.assertLess(gain.min(), 0.5)
        self.assertGreater(gain.min(), 0)

    def test_gated_pair_adds_up_to_the_raw_pair(self):
        rng = np.random.default_rng(3)
        target, residual = rng.normal(size=(2, 8 * F)).astype(np.float32)
        gain = gain_curve(np.array([0, 0, 1, 1, 1, 0, 0, 1], np.uint8), 8 * F)
        gated, rest = gate_pair(target, residual, gain)
        self.assertEqual((gated.dtype, rest.dtype), (np.float32, np.float32))
        np.testing.assert_allclose(gated.astype(np.float64) + rest, target.astype(np.float64) + residual, atol=1e-6)
        self.assertTrue(np.all(gated[:F] == 0))
        np.testing.assert_array_equal(gated[3 * F:4 * F], target[3 * F:4 * F])


class RecordTests(unittest.TestCase):
    def test_only_validated_prompts_have_thresholds(self):
        self.assertEqual(GATE_THRESHOLDS, {"singing voice": 0.36, "drums playing": 0.16})
        self.assertIsNone(gate_threshold("bass guitar playing"))
        self.assertIsNone(gate_threshold("man singing"))
        record = gate_record("singing voice", np.array([0, 1, 1], np.uint8))
        self.assertEqual((record["kind"], record["threshold"], record["open_frames"], record["ramp_samples"]),
                         ("presence_hold_ramp_v1", 0.36, 2, 2400))


if __name__ == "__main__":
    unittest.main()
