// Pure functions behind the explorer's numbers. Covered by metrics.test.js.

export const PROMPT_ORDER = ["vocals_singing", "vocals_man", "vocals_woman", "drums", "bass"];
export const CASE_ORDER = ["mix", "vocal-only", "accompaniment-only", "no-drums", "no-bass", "instrumental"];
export const CTX = { "10s": ["mix-ctx10a", "mix-ctx10b"], "20s": ["mix"], "30s": ["mix-ctx30"] };
export const CASE_TEXT = {
  mix: "full mix", "vocal-only": "vocals stem alone", "accompaniment-only": "everything except vocals",
  "no-drums": "mix without drums", "no-bass": "mix without bass", instrumental: "an instrumental section of the mix",
};

const finite = (v) => v != null && !Number.isNaN(v);
export const mean = (a) => { const b = a.filter(finite); return b.length ? b.reduce((x, y) => x + y, 0) / b.length : null; };
export const median = (a) => {
  const b = a.filter(finite).sort((x, y) => x - y);
  if (!b.length) return null;
  const m = b.length >> 1;
  return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2;
};
export const quantile = (a, q) => {
  const b = a.filter(finite).sort((x, y) => x - y);
  return b.length ? b[Math.min(b.length - 1, Math.floor(q * (b.length - 1) + 0.5))] : null;
};

/** Decision for one second: ok/reject/miss/false with a reference, acc/rej without one, null without presence. */
export function outcome(p, threshold, truth) {
  if (!finite(p)) return null;
  const accepted = p >= threshold;
  if (truth == null) return accepted ? "acc" : "rej";
  return truth ? (accepted ? "ok" : "miss") : (accepted ? "false" : "reject");
}

/** Rolling mean over `w` seconds, the window kept inside the series (same as the listening clips). */
export function clipMean(p, w) {
  if (!p) return null;
  const out = [];
  for (let i = 0; i < p.length; i++) {
    let a = Math.max(0, i - (w >> 1));
    const b = Math.min(p.length, a + w);
    a = Math.max(0, b - w);
    out.push(mean(p.slice(a, b)));
  }
  return out;
}

/** Power mean of dB values (the level of the combined audio, not the mean of the numbers). */
export function meanDb(values) {
  const v = (values || []).filter(finite);
  if (!v.length) return null;
  return 10 * Math.log10(mean(v.map((x) => 10 ** (x / 10))));
}

/** Statistics for a lane over seconds [a, b) of the lane (lane-local indices). */
export function laneStats(lane, threshold, clipWindow, a = 0, b = lane.n) {
  const st = { n: 0, acc: 0, miss: 0, fa: 0, present: 0 };
  const lo = Math.max(0, a), hi = Math.min(lane.n, b);
  if (lane.p) {
    for (let i = lo; i < hi; i++) {
      const o = outcome(lane.p[i], threshold, lane.truth ? lane.truth[i] : null);
      if (o == null) continue;
      st.n++;
      if (lane.p[i] >= threshold) st.acc++;
      if (o === "miss") st.miss++;
      if (o === "false") st.fa++;
      if (lane.truth && lane.truth[i]) st.present++;
    }
  }
  const slice = (arr) => (arr ? arr.slice(lo, hi) : []);
  return {
    ...st, presence: mean(slice(lane.p)), clip: mean(slice(clipMean(lane.p, clipWindow))),
    target: meanDb(slice(lane.target_db)), residual: meanDb(slice(lane.residual_db)), input: meanDb(slice(lane.input_db)),
    gain: mean(slice(lane.gain)),
  };
}

/** Balanced accuracy of thresholding `p` against `truth`; null if one class is empty. */
export function balancedAccuracy(p, truth, threshold) {
  let pres = 0, presOk = 0, abs = 0, absOk = 0;
  p.forEach((v, i) => {
    if (!finite(v)) return;
    if (truth[i]) { pres++; if (v >= threshold) presOk++; } else { abs++; if (v < threshold) absOk++; }
  });
  return pres && abs ? (presOk / pres + absOk / abs) / 2 : null;
}

/** Sum of positive leakage of other stems into a target (context_scores bleed record). */
export const leakage = (bleed) => Object.values(bleed || {}).reduce((s, x) => s + Math.max(0, x), 0);

/** Mean of the available 0-1 parts; higher is better. */
export function composite({ gain, leak, ba, fill }) {
  const parts = [gain, leak == null ? null : 1 - Math.min(1, leak), ba, fill == null ? null : 1 - Math.min(1, fill)];
  return mean(parts);
}

export function seams(chunkSeconds, overlapSeconds, n) {
  const out = [];
  if (!(chunkSeconds > overlapSeconds)) return out;
  for (let s = chunkSeconds - overlapSeconds; s < n; s += chunkSeconds - overlapSeconds) out.push([s, s + overlapSeconds]);
  return out;
}

export const fmtTime = (s) => {
  const neg = s < 0;
  s = Math.abs(s);
  const m = Math.floor(s / 60), r = Math.round(s - m * 60);
  return (neg ? "-" : "") + (m ? `${m}:${String(r).padStart(2, "0")}` : `${r}s`);
};
export const f2 = (v) => (finite(v) ? v.toFixed(2) : "-");
export const f1 = (v) => (finite(v) ? v.toFixed(1) : "-");
export const pct = (v) => (finite(v) ? `${Math.round(v * 100)}%` : "-");
