import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { INFO } from "../lib/info.js";
import { fmtTime } from "../lib/metrics.js";

export function Chip({ on, disabled, title, onClick, children }) {
  return (
    <button type="button" className="chip" aria-pressed={on ? "true" : "false"} disabled={disabled} title={title} onClick={onClick}>
      {children}
    </button>
  );
}

/** "?" button: hover (with a mouse) or click shows the help entry, with a link to the glossary. */
export function InfoButton({ k, label }) {
  const info = INFO[k];
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState({ left: 0, top: 0 });
  const btn = useRef(null), pop = useRef(null);
  const place = useCallback(() => {
    const r = btn.current.getBoundingClientRect(), w = pop.current?.offsetWidth || 380, hgt = pop.current?.offsetHeight || 200;
    const below = r.bottom + 8;
    setPos({ left: Math.max(16, Math.min(r.left, window.innerWidth - w - 16)),
             top: below + hgt < window.innerHeight || r.top - hgt - 8 < 0 ? below : r.top - hgt - 8 });
  }, []);
  useEffect(() => { if (open) place(); }, [open, place]);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (!btn.current?.contains(e.target) && !pop.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("click", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("click", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  if (!info) return null;
  const hover = typeof window !== "undefined" && window.matchMedia?.("(hover: hover)").matches;
  return (
    <>
      <button ref={btn} type="button" className="info" aria-label={`About ${label || info.t}`} aria-expanded={open}
        onClick={(e) => { e.stopPropagation(); setOpen(!open); }}
        onMouseEnter={() => hover && setOpen(true)}
        onMouseLeave={(e) => hover && !pop.current?.contains(e.relatedTarget) && setOpen(false)}>?</button>
      {open && (
        <div ref={pop} className="pop" role="dialog" style={pos} onMouseLeave={() => hover && setOpen(false)}>
          <b>{info.t}</b>
          <p>{info.d}</p>
          <p><span className="muted">Why it matters:</span> {info.w}</p>
          {info.v && <dl>{info.v.map(([a, b]) => <React.Fragment key={a}><dt>{a}</dt><dd>{b}</dd></React.Fragment>)}</dl>}
          {info.glossary && <a href={`#/wiki/glossary/${info.glossary}`} onClick={() => setOpen(false)}>Glossary entry</a>}
        </div>
      )}
    </>
  );
}

const PlayerContext = createContext(null);
export const usePlayer = () => useContext(PlayerContext);

/** One audio element for the whole app; play(url, from, to, label, songOffset) plays a lane-local range. */
export function PlayerProvider({ children }) {
  const audio = useRef(null);
  const [state, setState] = useState(null);
  const raf = useRef(0);
  const [time, setTime] = useState(null);
  if (!audio.current && typeof Audio !== "undefined") { audio.current = new Audio(); audio.current.preload = "none"; }
  const stop = useCallback(() => {
    audio.current?.pause();
    cancelAnimationFrame(raf.current);
    setState(null);
    setTime(null);
  }, []);
  const play = useCallback((url, from, to, label, songOffset = 0) => {
    const a = audio.current;
    if (!a || !url) return;
    const go = () => { a.currentTime = from; a.play().catch(() => setState((s) => s && { ...s, blocked: true })); };
    if (!a.src.endsWith(url)) { a.src = url; a.addEventListener("loadedmetadata", go, { once: true }); a.load(); } else go();
    setState({ url, from, to, label, songOffset });
    cancelAnimationFrame(raf.current);
    const tick = () => {
      if (a.currentTime >= to || a.ended) { stop(); return; }
      setTime(songOffset + a.currentTime);
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
  }, [stop]);
  useEffect(() => () => cancelAnimationFrame(raf.current), []);
  return <PlayerContext.Provider value={{ play, stop, state, time }}>{children}</PlayerContext.Provider>;
}

export function NowPlaying() {
  const { state, stop } = usePlayer();
  return (
    <div className="player" aria-live="polite">
      <button className="btn small" type="button" disabled={!state} onClick={stop}>Stop</button>
      <span className="now">{state ? (state.blocked ? "Playback was blocked; press play again." :
        `${state.label} ${fmtTime(state.songOffset + state.from)}-${fmtTime(state.songOffset + state.to)}`) : "Nothing playing"}</span>
    </div>
  );
}

/** Tracks an element's width for SVG charts. */
export function useWidth(ref, fallback = 900) {
  const [w, setW] = useState(fallback);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, Math.round(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

export function readCss(name) {
  if (typeof window === "undefined") return "#888";
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
}

export const store = {
  get(k, d) { try { const v = window.localStorage.getItem(`harmonic:${k}`); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { window.localStorage.setItem(`harmonic:${k}`, JSON.stringify(v)); } catch { /* storage unavailable */ } },
};
