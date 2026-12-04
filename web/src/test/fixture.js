// A small explorer dataset: one MUSDB-like track (mix at three contexts, no-drums) and one full song.
const n = 6;
const prompt = (p, truth, extra = {}) => ({
  p, truth, gain: truth.map((t) => (t ? 0.9 : null)), target_db: Array(p.length).fill(-20), residual_db: Array(p.length).fill(-18),
  target_over_input: 0.5, audio: { target: "audio/t.wav", residual: "audio/r.wav" }, ...extra,
});
const job = (c, start, seconds, prompts) => ({ job: `track-${c}`, case: c, start, seconds, input_db: Array(seconds).fill(-15), stems: [], prompts, audio: { input: "audio/i.wav" } });
const vocals = [0.9, 0.8, 0.1, 0.05, 0.7, 0.4];
const truthV = [1, 1, 0, 0, 1, 0];
const drums = [0.5, 0.5, 0.5, 0.05, 0.5, 0.5];

export const fixture = {
  kind: "harmonic.web-explorer.v1", app_version: "0.0.0",
  prompts: { vocals_singing: "singing voice", vocals_man: "man singing", vocals_woman: "woman singing", drums: "drums playing", bass: "bass guitar playing" },
  thresholds: { vocals_singing: 0.36, vocals_man: 0.1, vocals_woman: 0.06, drums: 0.16, bass: 0.36 },
  gate_thresholds: { vocals_singing: 0.36, vocals_man: null, vocals_woman: null, drums: 0.16, bass: null },
  analysis: {
    presence: { vocals_singing: { auc: 0.98, best: { threshold: 0.36 }, by_group: { quiet: { auc: 0.8, windows: 40 } } },
      drums: { auc: 0.95, best: { threshold: 0.16 } }, bass: { auc: 0.9, best: { threshold: 0.36, absent_recall: 0.69 } } },
    separation: { vocals_singing: { absent_ratio_median: 0.6, absent_pass: 0, absent_targets: 3 }, drums: { absent_ratio_median: 0.5, absent_pass: 1, absent_targets: 2 } },
    vocal_prompts_by_group: { quiet: { vocals_man: 0.45, vocals_singing: 0.86 } },
  },
  context_scores: { track: { vocals_singing: { "10s": { expected_target_gain: 0.9, bleed: { bass: 0.1, other: -0.01 } },
    "20s": { expected_target_gain: 0.85, bleed: { bass: 0.05 } }, "30s": { expected_target_gain: 0.8, bleed: {} } } } },
  tracks: [
    { id: "song", name: "Test Song", group: "full song (no reference stems)", kind: "song", seconds: n, input_db: Array(n).fill(-15),
      audio: { input: "audio/mix.wav" },
      versions: [
        { label: "singing voice 20s/2s", chunk_seconds: 4, overlap_seconds: 1, prompts: {
          vocals_singing: { p: vocals, gate: [1, 1, 0, 0, 1, 1], target_db: Array(n).fill(-20), residual_db: Array(n).fill(-18), target_over_input: 0.4,
            overlaps: [{ at: 3.5, bass: 0.2, low_mid: 0.1, vocal: 0.3, high: 0.1 }], audio: { target: "audio/st.wav", residual: "audio/sr.wav" } } } },
        { label: "singing voice 30s/4s", chunk_seconds: 6, overlap_seconds: 2, prompts: {
          vocals_singing: { p: vocals, target_db: Array(n).fill(-20), residual_db: Array(n).fill(-18), target_over_input: 0.4,
            overlaps: [{ at: 5, bass: 0.05, low_mid: 0.1, vocal: 0.1, high: 0.1 }], audio: { target: "audio/s3.wav", residual: "audio/s3r.wav" } } } },
      ] },
    { id: "track", name: "Test Track", group: "quiet", kind: "musdb", jobs: [
      job("mix", 10, n, { vocals_singing: prompt(vocals, truthV), drums: prompt(drums, [1, 1, 1, 0, 1, 1]) }),
      job("mix-ctx10a", 10, 3, { vocals_singing: prompt(vocals.slice(0, 3), truthV.slice(0, 3)) }),
      job("mix-ctx10b", 13, 3, { vocals_singing: prompt(vocals.slice(3), truthV.slice(3)) }),
      job("mix-ctx30", 8, 10, { vocals_singing: prompt([0, 0, ...vocals, 0, 0], [0, 0, ...truthV, 0, 0]) }),
      job("no-drums", 10, n, { drums: prompt([0.5, 0.05, 0.05, 0.05, 0.05, 0.05], [0, 0, 0, 0, 0, 0]) }),
    ] },
  ],
};
