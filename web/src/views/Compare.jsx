import React, { useState } from "react";
import { usePlayer } from "../components/common.jsx";
import { allLanes } from "../lib/lanes.js";
import { CTX, PROMPT_ORDER, f1, f2, fmtTime, laneStats, leakage, pct } from "../lib/metrics.js";

export default function Compare({ data, thresholds, clipWindow, pins, removePin, clearPins }) {
  const { play } = usePlayer();
  const musdb = data.tracks.filter((t) => t.kind === "musdb");
  const [ctxSong, setCtxSong] = useState(musdb[0]?.id);
  const resolved = pins.map((pin) => {
    const track = data.tracks.find((t) => t.id === pin.song);
    const lane = track && allLanes(track, data.prompts).find((l) => l.id === pin.lane);
    return lane ? { pin, track, lane, st: laneStats(lane, thresholds[lane.prompt], clipWindow, pin.a, pin.b) } : null;
  });
  const track = musdb.find((t) => t.id === ctxSong);
  const coreStart = track ? Math.min(...track.jobs.filter((j) => j.case === "mix").map((j) => j.start)) : 0;
  const ctxRows = [];
  if (track) {
    for (const p of PROMPT_ORDER) {
      for (const ctx of Object.keys(CTX)) {
        const v = data.context_scores?.[track.id]?.[p]?.[ctx];
        const wins = track.jobs.filter((j) => CTX[ctx].includes(j.case)).flatMap((j) => (j.prompts[p]?.p || []).map((x, i) => ({ p: x, truth: j.prompts[p].truth[i], t: j.start + i })))
          .filter((w) => w.t >= coreStart && w.t < coreStart + 20);
        if (!v && !wins.length) continue;
        const pres = wins.filter((w) => w.truth), abs = wins.filter((w) => !w.truth);
        ctxRows.push({ p, ctx, gain: v?.expected_target_gain, leak: v ? leakage(v.bleed) : null,
          rec: pres.length ? pres.filter((w) => w.p >= thresholds[p]).length / pres.length : null,
          rej: abs.length ? abs.filter((w) => w.p < thresholds[p]).length / abs.length : null });
      }
    }
  }
  return (
    <div className="stack">
      <div className="panel">
        <div className="row between"><h2>Pinned segments</h2><button className="btn small" type="button" disabled={!pins.length} onClick={clearPins}>Clear all</button></div>
        <p className="muted small">Pin a selection in the Timeline to compare it with others across songs, cases, contexts and prompts. Means over the segment at the current thresholds; a dash means the measurement does not exist for that lane.</p>
        {!pins.length ? <p className="empty">No pinned segments yet. Select a segment in the Timeline and press Pin.</p> : (
          <div className="tablewrap"><table>
            <thead><tr><th>Segment</th><th>song time</th><th>presence</th><th>clip</th><th>accepted</th><th>miss</th><th>false al.</th><th>target dB</th><th>target - input</th><th>resid dB</th><th>gain</th><th className="l">Play</th><th /></tr></thead>
            <tbody>{resolved.map((r, k) => r ? (
              <tr key={k}>
                <td>{r.track.name} / {r.lane.group} / {data.prompts[r.lane.prompt]}</td>
                <td className="mono">{fmtTime(r.lane.start + r.pin.a)}-{fmtTime(r.lane.start + r.pin.b)}</td>
                <td>{f2(r.st.presence)}</td><td>{f2(r.st.clip)}</td><td>{r.st.n ? pct(r.st.acc / r.st.n) : "-"}</td>
                <td>{r.lane.truth ? r.st.miss : "-"}</td><td>{r.lane.truth ? r.st.fa : "-"}</td><td>{f1(r.st.target)}</td>
                <td>{r.st.target != null && r.st.input != null ? f1(r.st.target - r.st.input) : "-"}</td><td>{f1(r.st.residual)}</td><td>{f2(r.st.gain)}</td>
                <td className="l">{["input", "target", "residual"].map((key) => (
                  <button key={key} className="btn small" type="button" style={{ marginRight: 4 }} disabled={!r.lane.audio[key]}
                    onClick={() => play(r.lane.audio[key], r.pin.a, r.pin.b, `${r.lane.title} / ${key}`, r.lane.start)}>{key.slice(0, 3)}</button>))}</td>
                <td><button className="btn small" type="button" onClick={() => removePin(k)}>Remove</button></td>
              </tr>) : <tr key={k}><td className="l muted" colSpan={13}>This segment's lane is no longer in the data.</td></tr>)}</tbody>
          </table></div>)}
      </div>
      {musdb.length > 0 && <div className="panel">
        <div className="row between"><h2>Context windows on the same audio</h2>
          <select id="context-track" value={ctxSong} aria-label="Track" onChange={(e) => setCtxSong(e.target.value)}>{musdb.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div>
        <p className="muted small">The mix separated with 10 s, 20 s and 30 s of context over the same 20 s core, per prompt. Gain is the expected stem's share kept in the target; leakage is other stems in it.</p>
        <div className="tablewrap"><table>
          <thead><tr><th className="l">prompt</th><th className="l">context</th><th>expected-stem gain</th><th>other-stem leakage</th><th>present recall</th><th>absent recall</th></tr></thead>
          <tbody>{ctxRows.map((r) => (
            <tr key={r.p + r.ctx}><td className="l">{data.prompts[r.p]}</td><td className="l mono">{r.ctx}</td>
              <td>{f2(r.gain)}{r.gain != null && <span className="bar" style={{ width: Math.max(0, r.gain) * 60 }} />}</td>
              <td>{f2(r.leak)}</td><td>{pct(r.rec)}</td><td>{pct(r.rej)}</td></tr>))}</tbody>
        </table></div>
      </div>}
    </div>
  );
}
