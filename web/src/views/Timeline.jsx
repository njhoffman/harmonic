import React, { useMemo, useState } from "react";
import Lane from "../components/Lane.jsx";
import { Chip, InfoButton, usePlayer } from "../components/common.jsx";
import { lanesFor } from "../lib/lanes.js";
import { CASE_ORDER, CASE_TEXT, CTX, PROMPT_ORDER, f1, f2, fmtTime, laneStats, median, pct } from "../lib/metrics.js";

const LAYERS = { presence: "Presence", clip: "Clip mean", threshold: "Threshold", target: "Target RMS", residual: "Residual RMS", input: "Input RMS", gain: "Target gain" };
const HIGHLIGHTS = [["all", "All seconds"], ["errors", "Misses and false alarms"], ["miss", "Misses"], ["false", "False alarms"], ["accepted", "Accepted"]];

function Legend({ layers, clipWindow }) {
  const item = (sw, text, k) => <span className="item" key={text}>{sw}{text}{k && <InfoButton k={k} label={text} />}</span>;
  const line = (v) => <i className="sw line" style={{ background: `var(${v})` }} />;
  const box = (v) => <i className="sw box" style={{ background: `var(${v})` }} key={v} />;
  return (
    <div className="legend">
      {layers.has("presence") && item(line("--s-presence"), "Presence (1 s mean)", "presence")}
      {layers.has("clip") && item(line("--s-clip"), `Clip mean (${clipWindow} s)`, "clip")}
      {layers.has("threshold") && item(<i className="sw dash" />, "Threshold", "threshold")}
      {layers.has("target") && item(line("--s-target"), "Target RMS", "target")}
      {layers.has("residual") && item(line("--s-residual"), "Residual RMS", "residual")}
      {layers.has("input") && item(line("--s-input"), "Input RMS", "input")}
      {layers.has("gain") && item(line("--s-gain"), "Target gain", "gain")}
      {item(<>{["--ok", "--reject", "--miss", "--false"].map(box)}</>, "Decision: accepted / rejected / miss / false alarm", "outcome")}
      {item(box("--truth"), "Reference stem present", "truth")}
      {item(box("--gate"), "Gate open", "gate")}
    </div>
  );
}

export default function Timeline({ data, view, setView, thresholds, setThreshold, resetThresholds, addPin, theme }) {
  const { play } = usePlayer();
  const track = data.tracks.find((t) => t.id === view.song) || data.tracks[0];
  const song = track.kind === "song";
  const [zoom, setZoom] = useState(null);
  const [sel, setSel] = useState(null);
  const filters = { cases: view.cases, contexts: view.contexts, prompts: view.prompts,
    versions: song ? (view.versions.size ? view.versions : new Set(track.versions.map((v) => v.label))) : new Set() };
  const lanes = useMemo(() => lanesFor(track, data.prompts, filters),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [track, data.prompts, view.cases, view.contexts, view.prompts, view.versions]);
  const toggle = (key, value) => { const next = new Set(view[key]); next.has(value) ? next.delete(value) : next.add(value); setView({ [key]: next }); };
  const available = new Set(song ? track.versions.flatMap((v) => Object.keys(v.prompts)) : PROMPT_ORDER);
  const full = lanes.length ? [Math.min(...lanes.map((l) => l.start)), Math.max(...lanes.map((l) => l.start + l.n))] : [0, 1];
  let [x0, x1] = full;
  if (zoom) { x0 = Math.max(x0, zoom[0]); x1 = Math.min(x1, zoom[1]); if (x1 - x0 < 2) [x0, x1] = full; }
  const select = (a, b, done) => {
    a = Math.floor(a); b = Math.ceil(b); if (b - a < 1) b = a + 1;
    setSel({ song: track.id, a, b, done });
  };
  const selection = sel && sel.song === track.id ? sel : null;
  const groups = [];
  for (const l of lanes) { if (!groups.length || groups.at(-1).name !== l.group) groups.push({ name: l.group, note: l.groupNote, lanes: [] }); groups.at(-1).lanes.push(l); }

  return (
    <div className="stack">
      <div className="panel">
        <div className="row"><span className="lbl">Song</span>
          <select id="song" value={track.id} aria-label="Song" onChange={(e) => { setView({ song: e.target.value }); setZoom(null); setSel(null); }}>
            {Object.entries(Object.groupBy ? Object.groupBy(data.tracks, (t) => t.group || "other") : { all: data.tracks }).map(([g, ts]) =>
              <optgroup key={g} label={g}>{ts.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</optgroup>)}
          </select>
          <span className="muted small">{song ? "Released recording: no reference stems, so decisions are not scored." : `${track.group}. Reference stems available.`}</span>
        </div>
        <div className="row"><span className="lbl">{song ? "Versions" : "Cases"}</span>
          <div className="chips">{song
            ? track.versions.map((v) => <Chip key={v.label} on={filters.versions.has(v.label)} onClick={() => {
                const next = new Set(filters.versions); next.has(v.label) ? next.delete(v.label) : next.add(v.label); setView({ versions: next }); }}>{v.label}</Chip>)
            : CASE_ORDER.map((c) => <Chip key={c} on={view.cases.has(c)} title={CASE_TEXT[c]}
                disabled={!track.jobs.some((j) => (j.case.startsWith("mix") ? "mix" : j.case) === c)} onClick={() => toggle("cases", c)}>{c}</Chip>)}
          </div>
        </div>
        {!song && <div className="row"><span className="lbl">Context</span>
          <div className="chips">{Object.keys(CTX).map((c) => <Chip key={c} on={view.contexts.has(c)} onClick={() => toggle("contexts", c)}>{c}</Chip>)}</div>
          <InfoButton k="context" /></div>}
        <div className="row"><span className="lbl">Prompts</span>
          <div className="chips">{PROMPT_ORDER.map((p) => <Chip key={p} on={view.prompts.has(p)} disabled={!available.has(p)}
            title={available.has(p) ? "" : "Not measured for this song"} onClick={() => toggle("prompts", p)}>{data.prompts[p]}</Chip>)}</div></div>
        <div className="row"><span className="lbl">Layers</span>
          <div className="chips">{Object.entries(LAYERS).map(([k, v]) => <Chip key={k} on={view.layers.has(k)} disabled={song && k === "gain"}
            title={song && k === "gain" ? "Needs reference stems" : ""} onClick={() => toggle("layers", k)}>{v}</Chip>)}</div></div>
        <div className="row"><span className="lbl">Highlight</span>
          <div className="chips">{HIGHLIGHTS.map(([k, v]) => <Chip key={k} on={view.highlight === k} disabled={song && !["all", "accepted"].includes(k)}
            onClick={() => setView({ highlight: k })}>{v}</Chip>)}</div><InfoButton k="outcome" /></div>
        <div className="row"><span className="lbl">Tuning</span>
          <label className="slider">clip mean window <input id="clip-window" type="range" min={2} max={12} step={1} value={view.clipWindow}
            onChange={(e) => setView({ clipWindow: +e.target.value })} /><span>{view.clipWindow} s</span></label>
          <InfoButton k="clip" />
          {PROMPT_ORDER.filter((p) => view.prompts.has(p) && available.has(p)).map((p) => (
            <label key={p} className="slider">{data.prompts[p]} <input id={`threshold-${p}`} type="range" min={0.02} max={0.94} step={0.02} value={thresholds[p]}
              onChange={(e) => setThreshold(p, +e.target.value)} /><span>{thresholds[p].toFixed(2)}</span></label>))}
          <button className="btn small" type="button" onClick={resetThresholds}>Reset thresholds</button></div>
        <div className="row"><span className="lbl">View</span>
          <span className="slider">{`Showing ${fmtTime(x0)}-${fmtTime(x1)}`}</span>
          <button className="btn small" type="button" disabled={!selection} onClick={() => setZoom([selection.a - 1, selection.b + 1])}>Zoom to selection</button>
          <button className="btn small" type="button" disabled={!zoom} onClick={() => setZoom(null)}>Show all</button>
          <span className="muted small">Drag across a lane to select a segment; click to play from a second.</span></div>
      </div>
      <Legend layers={view.layers} clipWindow={view.clipWindow} />
      {!lanes.length && <p className="empty">No lanes match the current filters. Turn on a case, context or prompt above.</p>}
      {groups.map((g) => (
        <div className="group" key={g.name}>
          <div className="ghead"><b>{g.name}</b><small>{g.note}</small></div>
          {g.lanes.map((l) => {
            const st = laneStats(l, thresholds[l.prompt], view.clipWindow);
            return (
              <div className="lane" key={l.id}>
                <div className="lhead"><b>{data.prompts[l.prompt]}</b>
                  {l.p ? <><span className="stat">threshold {thresholds[l.prompt].toFixed(2)}{data.gate_thresholds[l.prompt] ? " (gate)" : ""}</span>
                    <span className="stat">{st.acc}/{st.n} s accepted</span></> : <span className="stat warn">presence not measured</span>}
                  {l.truth && <><span className={`stat ${st.miss ? "warn" : ""}`}>{st.miss} miss</span><span className={`stat ${st.fa ? "bad" : ""}`}>{st.fa} false alarm</span></>}
                  {st.gain != null && <span className="stat">gain {f2(st.gain)}</span>}
                  <span className="stat">target {f1(st.target)} dB / input {f1(st.input)} dB</span>
                  {l.overlaps && <span className="stat">overlap disagreement (bass) median {f2(median(l.overlaps.map((o) => o.bass)))}</span>}
                </div>
                <Lane lane={l} prompts={data.prompts} threshold={thresholds[l.prompt]} gated={!!data.gate_thresholds[l.prompt]}
                  clipWindow={view.clipWindow} layers={view.layers} highlight={view.highlight} x0={x0} x1={x1}
                  selection={selection} onSelect={select} theme={theme} />
              </div>
            );
          })}
        </div>
      ))}
      {selection && selection.done && (
        <div className="selbox">
          <div className="row between"><b>Selection {fmtTime(selection.a)}-{fmtTime(selection.b)} ({selection.b - selection.a} s)</b>
            <button className="btn small" type="button" onClick={() => setSel(null)}>Clear selection</button></div>
          <div className="tablewrap" style={{ maxHeight: 240, overflow: "auto" }}>
            <table>
              <thead><tr><th>Lane</th><th>presence</th><th>clip</th><th>accepted</th><th>miss</th><th>false al.</th><th>target dB</th><th>resid dB</th><th>input dB</th><th>gain</th><th className="l">Play</th><th /></tr></thead>
              <tbody>{lanes.map((l) => {
                const la = Math.max(0, selection.a - l.start), lb = Math.min(l.n, selection.b - l.start);
                if (lb <= la) return null;
                const st = laneStats(l, thresholds[l.prompt], view.clipWindow, la, lb);
                return (
                  <tr key={l.id}>
                    <td>{l.group} / {data.prompts[l.prompt]}</td><td>{f2(st.presence)}</td><td>{f2(st.clip)}</td><td>{st.n ? pct(st.acc / st.n) : "-"}</td>
                    <td>{l.truth ? st.miss : "-"}</td><td>{l.truth ? st.fa : "-"}</td><td>{f1(st.target)}</td><td>{f1(st.residual)}</td><td>{f1(st.input)}</td><td>{f2(st.gain)}</td>
                    <td className="l">{["input", "target", "residual"].map((k) => (
                      <button key={k} className="btn small" type="button" disabled={!l.audio[k]} style={{ marginRight: 4 }}
                        onClick={() => play(l.audio[k], la, lb, `${l.title} / ${k}`, l.start)}>{k[0].toUpperCase() + k.slice(1)}</button>))}</td>
                    <td><button className="btn small" type="button" onClick={() => addPin({ song: track.id, lane: l.id, a: la, b: lb })}>Pin</button></td>
                  </tr>
                );
              })}</tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

