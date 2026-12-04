import { CASE_ORDER, CTX, PROMPT_ORDER, composite, leakage, mean, median, outcome, pct, quantile, f2 } from "./metrics.js";

/** Prompt x context rows over MUSDB mixes at the current thresholds. */
export function rankingRows(data, thresholds) {
  const musdb = data.tracks.filter((t) => t.kind === "musdb");
  const rows = [];
  for (const p of PROMPT_ORDER) {
    const t = thresholds[p];
    const wins = Object.fromEntries(Object.keys(CTX).map((c) => [c, { pres: 0, presOk: 0, abs: 0, absOk: 0 }]));
    musdb.forEach((tr) => tr.jobs.forEach((j) => {
      const c = Object.keys(CTX).find((k) => CTX[k].includes(j.case));
      const d = j.prompts[p];
      if (!c || !d) return;
      d.p.forEach((v, i) => {
        const w = wins[c];
        if (d.truth[i]) { w.pres++; if (v >= t) w.presOk++; } else { w.abs++; if (v < t) w.absOk++; }
      });
    }));
    const sep = data.analysis?.separation?.[p] || {}, pa = data.analysis?.presence?.[p] || {};
    for (const c of Object.keys(CTX)) {
      const gains = [], leaks = [];
      musdb.forEach((tr) => {
        const v = data.context_scores?.[tr.id]?.[p]?.[c];
        if (v) { gains.push(v.expected_target_gain); leaks.push(leakage(v.bleed)); }
      });
      const w = wins[c];
      const ba = w.pres && w.abs ? (w.presOk / w.pres + w.absOk / w.abs) / 2 : null;
      const row = { prompt: p, ctx: c, gain: median(gains), leak: median(leaks), ba, auc: pa.auc ?? null,
        fill: sep.absent_ratio_median ?? null, n: gains.length };
      row.composite = composite(row);
      if (row.n || row.ba != null) rows.push(row);
    }
  }
  return rows;
}

/** Full-song versions ranked by chunk-to-chunk consistency of the vocal target. */
export function songRows(track, thresholds) {
  return track.versions.map((v) => {
    const key = v.prompts.vocals_singing ? "vocals_singing" : v.prompts.vocals_man ? "vocals_man" : null;
    const d = key ? v.prompts[key] : null;
    const ov = d?.overlaps || [];
    return {
      label: v.label, prompt: key, chunk: `${v.chunk_seconds}s/${v.overlap_seconds}s`,
      bassMed: median(ov.map((r) => r.bass)), bassP90: quantile(ov.map((r) => r.bass), 0.9),
      vocMed: median(ov.map((r) => r.vocal)), vocP90: quantile(ov.map((r) => r.vocal), 0.9),
      tom: d?.target_over_input ?? null, accepted: d?.p ? mean(d.p.map((x) => (x == null ? null : x >= thresholds[key] ? 1 : 0))) : null,
      gateOpen: d?.gate ? mean(d.gate) : null,
      others: Object.keys(v.prompts).filter((k) => !k.startsWith("vocals")),
    };
  });
}

/** Case x prompt aggregation over MUSDB tracks (optionally one selection group). */
export function caseRows(data, thresholds, scope = "all") {
  const agg = {};
  data.tracks.filter((t) => t.kind === "musdb" && (scope === "all" || t.group === scope)).forEach((tr) => tr.jobs.forEach((j) => {
    const c = j.case === "mix" ? "mix" : j.case.startsWith("mix") ? null : j.case;
    if (!c) return;
    for (const p of PROMPT_ORDER) {
      const d = j.prompts[p];
      if (!d) continue;
      const a = (agg[`${c}|${p}`] ||= { c, p, n: 0, pres: 0, acc: 0, miss: 0, fa: 0, ratios: [], gains: [] });
      d.p.forEach((v, i) => {
        a.n++;
        if (d.truth[i]) a.pres++;
        if (v >= thresholds[p]) a.acc++;
        const o = outcome(v, thresholds[p], d.truth[i]);
        if (o === "miss") a.miss++;
        if (o === "false") a.fa++;
        if (d.gain[i] != null) a.gains.push(d.gain[i]);
      });
      a.ratios.push(d.target_over_input);
    }
  }));
  return Object.values(agg).map((a) => {
    const tom = median(a.ratios), g = median(a.gains), absent = a.pres === 0;
    let note = { level: "", text: "ok" };
    if (absent && tom > 0.3) note = { level: "bad", text: `fill-in: target holds ${pct(tom)} of input` };
    else if (absent && a.fa) note = { level: "bad", text: `${a.fa} s accepted with the stem removed` };
    else if (!absent && a.miss / Math.max(1, a.pres) > 0.15) note = { level: "warn", text: `${pct(a.miss / a.pres)} of present seconds missed` };
    else if (!absent && g != null && g < 0.7) note = { level: "warn", text: `weak extraction (gain ${f2(g)})` };
    return { ...a, tom, gain: g, note };
  }).sort((x, y) => CASE_ORDER.indexOf(x.c) - CASE_ORDER.indexOf(y.c) || PROMPT_ORDER.indexOf(x.p) - PROMPT_ORDER.indexOf(y.p));
}

/** Warnings, hints and suggestions derived from the data at the current thresholds. */
export function analysisCards(data, thresholds, rows, songs) {
  const cards = [], A = data.analysis, P = data.prompts;
  const add = (kind, title, text) => cards.push({ kind, title, text });
  if (A) {
    const fills = PROMPT_ORDER.map((p) => [p, A.separation[p]?.absent_ratio_median, A.separation[p]?.absent_pass, A.separation[p]?.absent_targets]).filter((x) => x[1] != null);
    if (fills.length) {
      const worst = [...fills].sort((a, b) => b[1] - a[1])[0];
      add("critical", "Absent targets are always filled in",
        `When the prompted stem is missing, SAM still returns a target holding ${pct(Math.min(...fills.map((f) => f[1])))}-${pct(Math.max(...fills.map((f) => f[1])))} of the input (median by prompt; worst ${P[worst[0]]}). Only ${fills.reduce((s, f) => s + (f[2] || 0), 0)} of ${fills.reduce((s, f) => s + (f[3] || 0), 0)} absent targets stayed quiet. Use the gated streams, never a raw target, where presence matters.`);
    }
    const bass = A.presence.bass?.best;
    if (bass) add("warning", "Bass presence fires on guitar",
      `bass guitar playing rejects only ${pct(bass.absent_recall)} of absent-bass seconds at ${bass.threshold}. Owner listening heard guitar in every high-presence absent-bass target. Bass stays ungated and low-confidence until another prompt is found.`);
    const lows = [];
    Object.entries(A.vocal_prompts_by_group || {}).forEach(([g, v]) => Object.entries(v).forEach(([p, m]) => { if (typeof m === "number" && m < 0.7) lows.push(`${P[p] || p} on ${g} (${f2(m)})`); }));
    if (lows.length) add("warning", "Vocal prompts that fail on some material", `Median vocal gain below 0.70: ${lows.slice(0, 4).join("; ")}. singing voice is the most even across register groups.`);
    for (const p of ["vocals_singing", "drums"]) {
      Object.entries(A.presence[p]?.by_group || {}).forEach(([g, v]) => {
        if (v.auc != null && v.auc < 0.85) add("warning", `${P[p]} presence is weak on ${g}`, `Window AUC ${f2(v.auc)} (${v.windows} windows). Expect more misses or false alarms; check by ear before relying on the gate.`);
      });
    }
  }
  const best = [...rows].sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0))[0];
  if (best) add("hint", `Best extraction: ${P[best.prompt]} at ${best.ctx}`,
    `Composite ${f2(best.composite)} (stem gain ${f2(best.gain)}, leakage ${f2(best.leak)}, presence balanced accuracy ${pct(best.ba)}). Context changes gain by a few hundredths; the prompt matters more for presence and fill-in.`);
  add("hint", "Presence is unreliable at a job's edges",
    "singing voice misses 27% of present first seconds and 12% of last seconds of a job, against 5-7% elsewhere. Songs stitched since v0.26.0 blend presence at each overlap's midpoint to avoid both edges; single excerpts keep weak edges.");
  add("hint", "Per-song thresholds do not beat the fixed ones without labels",
    "Each track's best cutoff ranges 0.14-0.56 for vocals, but Otsu, a halfway Otsu and a Gaussian mixture on a song's own presence never beat the fixed 0.36 / 0.16 on average. The fixed cutoffs stay.");
  const consistent = songs.filter((r) => r.bassP90 != null).sort((a, b) => a.bassP90 - b.bassP90)[0];
  if (consistent) add("hint", `Most consistent full-song version: ${consistent.label}`,
    `Lowest bass disagreement across chunk overlaps (p90 ${f2(consistent.bassP90)}). The owner preferred singing voice 20s/2s by ear; compare 30s/4s with seams shown before changing the default.`);
  const changed = PROMPT_ORDER.filter((p) => Math.abs(thresholds[p] - data.thresholds[p]) > 1e-9);
  if (changed.length) add("suggest", "Thresholds changed from the defaults",
    `${changed.map((p) => `${P[p]} ${data.thresholds[p]} -> ${thresholds[p].toFixed(2)}`).join(", ")}. The tables follow these values; the bundle gate still uses presence_gate.py.`);
  add("suggest", "Next checks", "Listen to the gate-review packet (intro and short gate closes); compare 30s/4s with 20s/2s at the 127 s seam; try a bass presence prompt that does not fire on guitar.");
  return cards;
}
