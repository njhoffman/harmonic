import React, { useRef, useState } from "react";
import { clipMean, f1, f2, fmtTime, outcome } from "../lib/metrics.js";
import { readCss, usePlayer, useWidth } from "./common.jsx";

const OUT_COLOR = { ok: "--ok", reject: "--reject", miss: "--miss", false: "--false", acc: "--truth", rej: "--reject" };
const OUT_TEXT = { ok: "accepted, stem present", reject: "rejected, stem absent", miss: "MISS: present, rejected",
  false: "FALSE ALARM: absent, accepted", acc: "accepted", rej: "rejected" };

function path(values, X, Y, offset) {
  let d = "", pen = false;
  values.forEach((v, i) => {
    if (v == null) { pen = false; return; }
    d += `${pen ? "L" : "M"}${X(offset + i + 0.5).toFixed(1)},${Y(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

/** One lane: presence panel, level panel (dBFS), gain panel, decision/reference/gate strips, axis. */
export default function Lane({ lane, prompts, threshold, gated, clipWindow, layers, highlight, x0, x1, selection, onSelect, theme }) {
  const box = useRef(null), svg = useRef(null);
  const W = useWidth(box);
  const { play, time } = usePlayer();
  const [hover, setHover] = useState(null);
  const drag = useRef(null);
  const c = (name) => readCss(name) + (theme ? "" : "");
  const padL = 34, padR = 10, top = 6, gap = 14, sH = 7;
  const showP = lane.p && ["presence", "clip", "threshold"].some((k) => layers.has(k));
  const showDb = ["target", "residual", "input"].some((k) => layers.has(k));
  const showGain = layers.has("gain") && lane.gain && lane.gain.some((v) => v != null);
  const panels = {};
  let y = top;
  if (showP) { panels.p = y; y += 64 + gap; }
  if (showDb) { panels.d = y; y += 46 + gap; }
  if (showGain) { panels.g = y; y += 30 + gap; }
  const stripY = y;
  const strips = [lane.p && "decision", lane.truth && "truth", lane.gate && "gate"].filter(Boolean);
  y += strips.length * (sH + 3);
  const H = y + 14;
  const cw = (W - padL - padR) / (x1 - x0);
  const X = (s) => padL + (s - x0) * cw;
  const clip = lane.p ? clipMean(lane.p, clipWindow) : null;
  const toSong = (e) => { const r = svg.current.getBoundingClientRect(); return x0 + ((e.clientX - r.left) * W / r.width - padL) / cw; };
  const span = x1 - x0, step = span > 200 ? 30 : span > 80 ? 10 : span > 30 ? 5 : span > 12 ? 2 : 1;
  const ticks = [];
  for (let s = Math.ceil(x0 / step) * step; s <= x1; s += step) ticks.push(s);
  const sel = selection && selection.b > x0 && selection.a < x1 ? [Math.max(x0, selection.a), Math.min(x1, selection.b)] : null;
  const PY = (v) => panels.p + (1 - Math.min(1, v)) * 64;
  const DY = (v) => panels.d + (1 - (Math.max(-60, Math.min(0, v)) + 60) / 60) * 46;
  const GY = (v) => panels.g + (1 - Math.max(0, Math.min(1, v))) * 30;

  const onMove = (e) => {
    const s = toSong(e), i = Math.floor(s - lane.start);
    if (drag.current) {
      if (Math.abs(s - drag.current.a) > 0.5) drag.current.moved = true;
      if (drag.current.moved) onSelect(Math.min(drag.current.a, s), Math.max(drag.current.a, s), false);
    }
    setHover(i >= 0 && i < lane.n ? { i, x: e.clientX, y: e.clientY } : null);
  };
  const onUp = (e) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.moved) { onSelect(Math.min(d.a, toSong(e)), Math.max(d.a, toSong(e)), true); return; }
    const s = Math.floor(toSong(e) - lane.start);
    if (s >= 0 && s < lane.n) {
      const url = lane.audio.target || lane.audio.input;
      play(url, s, Math.min(lane.n, s + 6), `${lane.title} / ${lane.audio.target ? "target" : "input"}`, lane.start);
    }
  };

  const decision = (i) => outcome(lane.p?.[i], threshold, lane.truth ? lane.truth[i] : null);
  const keep = (o) => highlight === "errors" ? o === "miss" || o === "false" : highlight === "accepted" ? ["ok", "false", "acc"].includes(o) : o === highlight;
  const h = hover && hover.i;
  return (
    <div ref={box}>
      <svg ref={svg} className="chart" viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={lane.title}>
        <defs><clipPath id={`clip-${lane.id}`}><rect x={padL} y={0} width={W - padL - padR} height={H} /></clipPath></defs>
        <g clipPath={`url(#clip-${lane.id})`}>
          {lane.seams.map(([a, b]) => <rect key={a} x={X(a)} y={top} width={Math.max(1, (b - a) * cw)} height={stripY - top - gap} fill={c("--grid")} />)}
          {highlight !== "all" && lane.p && lane.p.map((_, i) => {
            const o = decision(i);
            return keep(o) ? <rect key={i} x={X(lane.start + i)} y={top} width={cw} height={stripY - top} opacity={0.12}
              fill={c(o === "false" ? "--false" : o === "miss" ? "--miss" : "--accent")} /> : null;
          })}
          {showP && layers.has("clip") && <path d={path(clip, X, PY, lane.start)} fill="none" stroke={c("--s-clip")} strokeWidth={2} strokeLinejoin="round" />}
          {showP && layers.has("presence") && <path d={path(lane.p, X, PY, lane.start)} fill="none" stroke={c("--s-presence")} strokeWidth={2} strokeLinejoin="round" />}
          {showDb && layers.has("input") && <path d={path(lane.input_db, X, DY, lane.start)} fill="none" stroke={c("--s-input")} strokeWidth={1.5} />}
          {showDb && layers.has("residual") && <path d={path(lane.residual_db, X, DY, lane.start)} fill="none" stroke={c("--s-residual")} strokeWidth={1.5} />}
          {showDb && layers.has("target") && <path d={path(lane.target_db, X, DY, lane.start)} fill="none" stroke={c("--s-target")} strokeWidth={2} />}
          {showGain && <path d={path(lane.gain, X, GY, lane.start)} fill="none" stroke={c("--s-gain")} strokeWidth={2} />}
          {strips.map((kind, row) => lane.p && Array.from({ length: lane.n }, (_, i) => {
            const fill = kind === "decision" ? OUT_COLOR[decision(i)] : kind === "truth" ? (lane.truth[i] ? "--truth" : null) : (lane.gate[i] ? "--gate" : null);
            return fill ? <rect key={`${kind}${i}`} x={X(lane.start + i) + 0.5} y={stripY + row * (sH + 3)} width={Math.max(1, cw - 1)} height={sH} rx={1} fill={c(fill)} /> : null;
          }))}
        </g>
        {showP && [0, 0.5, 1].map((v) => <g key={v}><line x1={padL} x2={W - padR} y1={PY(v)} y2={PY(v)} stroke={c("--grid")} /><text x={padL - 5} y={PY(v) + 3} textAnchor="end">{v.toFixed(1)}</text></g>)}
        {showP && layers.has("threshold") && <>
          <line x1={padL} x2={W - padR} y1={PY(threshold)} y2={PY(threshold)} stroke={c("--fg")} strokeWidth={1.2} strokeDasharray="4 3" />
          <text x={W - padR} y={PY(threshold) - 3} textAnchor="end">{`threshold ${threshold.toFixed(2)}${gated ? " (gate)" : ""}`}</text></>}
        {showDb && [0, -30, -60].map((v) => <g key={v}><line x1={padL} x2={W - padR} y1={DY(v)} y2={DY(v)} stroke={c("--grid")} /><text x={padL - 5} y={DY(v) + 3} textAnchor="end">{v}</text></g>)}
        {showDb && <text x={W - padR} y={panels.d + 9} textAnchor="end">dBFS</text>}
        {showGain && <><text x={padL - 5} y={GY(1) + 3} textAnchor="end">1</text><text x={padL - 5} y={GY(0) + 3} textAnchor="end">0</text><text x={W - padR} y={panels.g + 9} textAnchor="end">gain</text></>}
        {ticks.map((s) => <text key={s} x={X(s)} y={H - 2} textAnchor="middle">{fmtTime(s)}</text>)}
        {sel && <rect x={X(sel[0])} y={top} width={X(sel[1]) - X(sel[0])} height={y - top} fill={c("--accent")} opacity={0.14} />}
        {h != null && <line x1={X(lane.start + h + 0.5)} x2={X(lane.start + h + 0.5)} y1={top} y2={y} stroke={c("--fg-2")} />}
        {time != null && time >= x0 && time <= x1 && <line x1={X(time)} x2={X(time)} y1={top} y2={y} stroke={c("--accent")} strokeWidth={2} />}
        <rect x={padL} y={0} width={W - padL - padR} height={H} fill="transparent" style={{ cursor: "crosshair" }}
          onPointerDown={(e) => { drag.current = { a: toSong(e), moved: false }; e.currentTarget.setPointerCapture?.(e.pointerId); }}
          onPointerMove={onMove} onPointerUp={onUp} onPointerLeave={() => setHover(null)} />
      </svg>
      {hover && (
        <div className="tip" style={{ left: Math.min(hover.x + 14, window.innerWidth - 240), top: Math.min(hover.y + 14, window.innerHeight - 170) }}>
          <div><b>{fmtTime(lane.start + h)}-{fmtTime(lane.start + h + 1)}</b> <span className="k">{prompts[lane.prompt]}</span></div>
          {lane.p && <div><span className="k">presence</span> {f2(lane.p[h])} <span className="k">clip</span> {f2(clip[h])} <span className="k">thr</span> {threshold.toFixed(2)}</div>}
          <div><span className="k">target</span> {f1(lane.target_db[h])} <span className="k">resid</span> {f1(lane.residual_db?.[h])} <span className="k">input</span> {f1(lane.input_db[h])} dB</div>
          {lane.gain?.[h] != null && <div><span className="k">target gain</span> {f2(lane.gain[h])}</div>}
          {lane.truth && <div><span className="k">reference</span> {lane.truth[h] ? "present" : "absent"}</div>}
          {lane.gate && <div><span className="k">gate</span> {lane.gate[h] ? "open" : "closed"}</div>}
          {decision(h) && <div>{OUT_TEXT[decision(h)]}</div>}
          <div className="k">click: play from here; drag: select</div>
        </div>
      )}
    </div>
  );
}
