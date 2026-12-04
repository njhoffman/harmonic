import React, { useMemo, useState } from "react";
import { Chip, InfoButton, store } from "../components/common.jsx";
import { analysisCards, caseRows, rankingRows, songRows } from "../lib/overview.js";
import { f2, pct } from "../lib/metrics.js";

const RANK_COLS = [
  { k: "composite", t: "composite", info: "composite", fmt: f2, better: "high" }, { k: "gain", t: "stem gain", info: "gain", fmt: f2, better: "high" },
  { k: "leak", t: "leakage", fmt: f2, better: "low" }, { k: "ba", t: "presence bal. acc.", info: "presence", fmt: pct, better: "high" },
  { k: "auc", t: "presence AUC", fmt: f2, better: "high" }, { k: "fill", t: "absent fill-in", fmt: f2, better: "low" }];
const SONG_COLS = [["bassP90", "bass p90", "low"], ["bassMed", "bass median", "low"], ["vocP90", "vocal p90", "low"], ["vocMed", "vocal median", "low"],
  ["tom", "target / mix", "high"], ["accepted", "accepted", "high"]];

const sorter = (key, better) => (a, b) => {
  const av = a[key], bv = b[key];
  if (av == null) return 1;
  if (bv == null) return -1;
  return better === "low" ? av - bv : bv - av;
};

export default function Overview({ data, thresholds }) {
  const [rankBy, setRankBy] = useState(store.get("rankBy", "composite"));
  const [songBy, setSongBy] = useState("bassP90");
  const [scope, setScope] = useState("all");
  const songTrack = data.tracks.find((t) => t.kind === "song");
  const rows = useMemo(() => rankingRows(data, thresholds), [data, thresholds]);
  const songs = useMemo(() => (songTrack ? songRows(songTrack, thresholds) : []), [songTrack, thresholds]);
  const cases = useMemo(() => caseRows(data, thresholds, scope), [data, thresholds, scope]);
  const cards = useMemo(() => analysisCards(data, thresholds, rows, songs), [data, thresholds, rows, songs]);
  const col = RANK_COLS.find((c) => c.k === rankBy) || RANK_COLS[0];
  const ranked = [...rows].sort(sorter(col.k, col.better));
  const best = Object.fromEntries(RANK_COLS.map((c) => {
    const vals = rows.map((r) => r[c.k]).filter((v) => v != null);
    return [c.k, c.better === "high" ? Math.max(...vals) : Math.min(...vals)];
  }));
  const songCol = SONG_COLS.find((c) => c[0] === songBy);
  const groups = [...new Set(data.tracks.filter((t) => t.kind === "musdb").map((t) => t.group))];
  const pick = (k) => { setRankBy(k); store.set("rankBy", k); };

  return (
    <div className="stack">
      <div className="panel">
        <h2>What this shows</h2>
        <p className="muted" style={{ maxWidth: "90ch" }}>SAM Audio separates one prompt at a time into a <b>target</b> (the prompted sound) and a <b>residual</b> (everything else). PE-A-Frame <b>presence</b> estimates every 40 ms whether the prompted sound is playing; here it is averaged per second. MUSDB18 tracks come with reference stems, so every second can be scored; full songs such as Billie Jean have no reference, so owner listening is the ground truth. Thresholds and the clip window are set in the Timeline and every table here follows them. The <a href="#/wiki/index">wiki</a> explains the terms and the science.</p>
      </div>
      <div className="panel">
        <div className="row between"><h2>Analysis: warnings, hints and suggestions</h2><span className="muted small">{cards.length} items at the current thresholds</span></div>
        <div className="cards">{cards.map((c) => (
          <div key={c.title} className={`card ${c.kind}`}><span className="kind">{c.kind === "suggest" ? "suggestion" : c.kind}</span><b>{c.title}</b><p className="small">{c.text}</p></div>))}</div>
      </div>
      <div className="grid2">
        {rows.length > 0 && <div className="panel">
          <div className="row between"><h2>Prompt and context ranking (MUSDB18 mixes)</h2>
            <label className="row" style={{ gap: 6 }}><span className="lbl" style={{ minWidth: 0 }}>Rank by</span>
              <select id="rank-by" value={rankBy} onChange={(e) => pick(e.target.value)}>{RANK_COLS.map((c) => <option key={c.k} value={c.k}>{c.t}</option>)}</select></label></div>
          <p className="muted small">Each row extracts one stem with a prompt and a context window. Medians over the shared 20 s core; click a column to sort. <InfoButton k="composite" /></p>
          <div className="tablewrap"><table>
            <thead><tr><th>#</th><th className="l">prompt</th><th className="l">context</th>{RANK_COLS.map((c) => (
              <th key={c.k} className="sort" title={`Sort (${c.better} is better)`} onClick={() => pick(c.k)}>{c.t}{c.k === rankBy ? " ▾" : ""}</th>))}</tr></thead>
            <tbody>{ranked.map((r, i) => (
              <tr key={r.prompt + r.ctx}><td className="rank">{i + 1}</td><td className="l">{data.prompts[r.prompt]}</td><td className="l mono">{r.ctx}</td>
                {RANK_COLS.map((c) => <td key={c.k} style={r[c.k] === best[c.k] ? { fontWeight: 600 } : undefined}>{c.fmt(r[c.k])}</td>)}</tr>))}</tbody>
          </table></div>
        </div>}
        {songTrack && <div className="panel">
          <div className="row between"><h2>{songTrack.name}: versions</h2>
            <label className="row" style={{ gap: 6 }}><span className="lbl" style={{ minWidth: 0 }}>Rank by</span>
              <select id="song-rank-by" value={songBy} onChange={(e) => setSongBy(e.target.value)}>{SONG_COLS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label></div>
          <p className="muted small">No reference stems, so the ranking uses chunk-to-chunk consistency of the vocal target: in each overlap two neighbouring chunks separated the same audio (lower is better). <InfoButton k="disagree" /></p>
          <div className="tablewrap"><table>
            <thead><tr><th>#</th><th className="l">version</th><th className="l">chunks</th>{SONG_COLS.map(([k, t]) => <th key={k}>{t}</th>)}<th className="l">also</th></tr></thead>
            <tbody>{[...songs].sort(sorter(songCol[0], songCol[2])).map((r, i) => (
              <tr key={r.label}><td className="rank">{i + 1}</td><td className="l">{r.label}</td><td className="l mono">{r.chunk}</td>
                <td>{f2(r.bassP90)}</td><td>{f2(r.bassMed)}</td><td>{f2(r.vocP90)}</td><td>{f2(r.vocMed)}</td><td>{f2(r.tom)}</td><td>{pct(r.accepted)}</td>
                <td className="l">{r.others.map((k) => data.prompts[k]).join(", ")}</td></tr>))}</tbody>
          </table></div>
        </div>}
      </div>
      {cases.length > 0 && <div className="panel">
        <div className="row between"><h2>Separation cases by prompt</h2>
          <div className="chips">{["all", ...groups].map((g) => <Chip key={g} on={scope === g} onClick={() => setScope(g)}>{g === "all" ? "all tracks" : g}</Chip>)}</div></div>
        <p className="muted small">Per-second decisions at the current thresholds, pooled over the MUSDB18 tracks. A case removes stems from the mix, so a prompt whose stem was removed should be rejected everywhere and its target should be silent.</p>
        <div className="tablewrap"><table>
          <thead><tr><th className="l">case</th><th className="l">prompt</th><th>seconds</th><th>stem present</th><th>accepted</th><th>misses</th><th>false alarms</th><th>target / input</th><th>stem gain</th><th className="l">reading</th></tr></thead>
          <tbody>{cases.map((a) => (
            <tr key={a.c + a.p}><td className="l">{a.c}</td><td className="l">{data.prompts[a.p]}</td><td>{a.n}</td><td>{pct(a.pres / a.n)}</td><td>{pct(a.acc / a.n)}</td>
              <td>{a.miss}</td><td>{a.fa}</td><td>{f2(a.tom)}</td><td>{f2(a.gain)}</td><td className="l"><span className={`stat ${a.note.level}`}>{a.note.text}</span></td></tr>))}</tbody>
        </table></div>
      </div>}
    </div>
  );
}
