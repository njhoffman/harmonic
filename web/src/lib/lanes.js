import { CASE_ORDER, CASE_TEXT, CTX, PROMPT_ORDER, fmtTime, seams } from "./metrics.js";

const contextOf = (jobCase) => Object.keys(CTX).find((c) => CTX[c].includes(jobCase));

/**
 * Lanes for one track under the current filters. A lane is one prompt on one job (MUSDB)
 * or one prompt of one version (full song), with the per-second series the charts need.
 * filters: { cases:Set, contexts:Set, prompts:Set, versions:Set }
 */
export function lanesFor(track, prompts, filters) {
  const lanes = [];
  if (track.kind === "song") {
    for (const v of track.versions) {
      if (filters.versions.size && !filters.versions.has(v.label)) continue;
      for (const p of PROMPT_ORDER) {
        const d = v.prompts[p];
        if (!d || !filters.prompts.has(p)) continue;
        lanes.push({
          id: `${track.id}|${v.label}|${p}`, title: `${v.label} / ${prompts[p]}`, group: v.label,
          groupNote: `${v.chunk_seconds}s chunks, ${v.overlap_seconds}s overlap`, prompt: p, start: 0, n: track.seconds,
          p: d.p || null, truth: null, gain: null, gate: d.gate || null,
          target_db: d.target_db, residual_db: d.residual_db, input_db: track.input_db,
          seams: seams(v.chunk_seconds, v.overlap_seconds, track.seconds), overlaps: d.overlaps || null,
          audio: { input: track.audio.input, target: d.audio?.target || null, residual: d.audio?.residual || null },
        });
      }
    }
    return lanes;
  }
  const order = (j) => (j.case.startsWith("mix") ? ["mix-ctx10a", "mix-ctx10b", "mix", "mix-ctx30"].indexOf(j.case)
    : 10 + CASE_ORDER.indexOf(j.case));
  const jobs = track.jobs.filter((j) => {
    if (j.case.startsWith("mix")) return filters.cases.has("mix") && filters.contexts.has(contextOf(j.case));
    return filters.cases.has(j.case);
  }).sort((a, b) => order(a) - order(b));
  for (const j of jobs) {
    for (const p of PROMPT_ORDER) {
      const d = j.prompts[p];
      if (!d || !filters.prompts.has(p)) continue;
      const mixCase = j.case.startsWith("mix");
      lanes.push({
        id: `${track.id}|${j.case}|${p}`, title: `${track.name} / ${j.case} / ${prompts[p]}`,
        group: mixCase ? `mix @ ${contextOf(j.case)} context` : j.case,
        groupNote: `${CASE_TEXT[mixCase ? "mix" : j.case]}; job ${j.case} ${fmtTime(j.start)}-${fmtTime(j.start + j.seconds)}`,
        prompt: p, start: j.start, n: j.seconds, p: d.p, truth: d.truth, gain: d.gain, gate: null,
        target_db: d.target_db, residual_db: d.residual_db, input_db: j.input_db, seams: [], overlaps: null,
        audio: { input: j.audio.input, target: d.audio?.target || null, residual: d.audio?.residual || null },
      });
    }
  }
  return lanes;
}

/** Every lane of a track regardless of filters (used to resolve pinned segments). */
export function allLanes(track, prompts) {
  return lanesFor(track, prompts, {
    cases: new Set(CASE_ORDER), contexts: new Set(Object.keys(CTX)), prompts: new Set(PROMPT_ORDER), versions: new Set(),
  });
}
