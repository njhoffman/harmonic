import React, { useCallback, useEffect, useState } from "react";
import { NowPlaying, PlayerProvider, store } from "./components/common.jsx";
import Compare from "./views/Compare.jsx";
import Overview from "./views/Overview.jsx";
import Timeline from "./views/Timeline.jsx";
import Wiki from "./views/Wiki.jsx";

/** Route from the hash: #/overview, #/timeline, #/compare, #/wiki/<page>[/<anchor>]. */
export function parseRoute(hash) {
  const parts = (hash || "").replace(/^#\/?/, "").split("/").filter(Boolean);
  const view = ["overview", "timeline", "compare", "wiki"].includes(parts[0]) ? parts[0] : "overview";
  return { view, page: view === "wiki" ? parts[1] || "index" : null, anchor: view === "wiki" ? parts[2] || null : null };
}

const setOf = (key, fallback) => new Set(store.get(key, fallback));

export default function App({ initialData = null, fetchData = true }) {
  const [route, setRoute] = useState(() => parseRoute(typeof window !== "undefined" ? window.location.hash : ""));
  const [data, setData] = useState(initialData);
  const [error, setError] = useState(null);
  const [theme, setTheme] = useState(0);
  const [view, setViewState] = useState(() => ({
    song: store.get("song", null), cases: setOf("cases", ["mix", "vocal-only", "accompaniment-only", "no-drums", "no-bass", "instrumental"]),
    contexts: setOf("contexts", ["20s"]), prompts: setOf("prompts", ["vocals_singing", "drums", "bass"]), versions: setOf("versions", []),
    layers: setOf("layers", ["presence", "clip", "threshold", "target", "input"]), highlight: "all", clipWindow: 6,
  }));
  const [overrides, setOverrides] = useState({});
  const [pins, setPins] = useState(() => store.get("pins", []));

  useEffect(() => {
    const onHash = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onHash);
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const onTheme = () => setTheme((t) => t + 1);
    mq?.addEventListener?.("change", onTheme);
    return () => { window.removeEventListener("hashchange", onHash); mq?.removeEventListener?.("change", onTheme); };
  }, []);
  useEffect(() => {
    if (!fetchData || initialData) return;
    fetch("data/explorer.json").then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(setData).catch((e) => setError(String(e.message || e)));
  }, [fetchData, initialData]);

  const setView = useCallback((patch) => setViewState((v) => {
    const next = { ...v, ...patch };
    for (const [k, val] of Object.entries(patch)) store.set(k, val instanceof Set ? [...val] : val);
    return next;
  }), []);
  const thresholds = data ? Object.fromEntries(Object.keys(data.prompts).map((p) => [p, overrides[p] ?? data.thresholds[p]])) : {};
  const savePins = (next) => { setPins(next); store.set("pins", next); };

  const tabs = [["overview", "Overview"], ["timeline", "Timeline"], ["compare", "Compare"], ["wiki", "Wiki"]];
  const needsData = route.view !== "wiki";
  return (
    <PlayerProvider>
      <header className="top gut"><div className="inner">
        <p className="brand">Harmonic<small>{data?.app_version ? `v${data.app_version}` : ""}</small></p>
        <nav className="tabs" aria-label="Views">{tabs.map(([k, t]) => (
          <a key={k} href={`#/${k}`} aria-current={route.view === k ? "page" : undefined}>{t}</a>))}</nav>
        <NowPlaying />
      </div></header>
      <main className="gut"><div className="inner">
        {route.view === "wiki" && <Wiki page={route.page} anchor={route.anchor} />}
        {needsData && !data && (
          <div className="panel"><h2>{error ? "No explorer data" : "Loading explorer data"}</h2>
            {error && <p className="muted">Could not load data/explorer.json ({error}). Run <code>just web-build</code> to build it from the local evidence in data/, then reload. The <a href="#/wiki/index">wiki</a> works without it.</p>}</div>)}
        {needsData && data && route.view === "overview" && <Overview data={data} thresholds={thresholds} />}
        {needsData && data && route.view === "timeline" && (
          <Timeline data={data} view={view} setView={setView} thresholds={thresholds} theme={theme}
            setThreshold={(p, v) => setOverrides((o) => ({ ...o, [p]: v }))} resetThresholds={() => setOverrides({})}
            addPin={(pin) => savePins([...pins, pin])} />)}
        {needsData && data && route.view === "compare" && (
          <Compare data={data} thresholds={thresholds} clipWindow={view.clipWindow} pins={pins}
            removePin={(k) => savePins(pins.filter((_, i) => i !== k))} clearPins={() => savePins([])} />)}
      </div></main>
    </PlayerProvider>
  );
}
