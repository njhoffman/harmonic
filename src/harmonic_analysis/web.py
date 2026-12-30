"""Data builder and local server for the Harmonic web interface (`harmonic-web`).

`build` reads local evidence (MUSDB18 runs, full-song versions) listed in a sources file
and writes `explorer.json` plus an audio index under the output directory. It never
modifies anything under `data/`; derived input audio is cached under the output directory.
`serve` serves the built React app, the explorer data and the indexed WAVs (localhost by
default; `--host 0.0.0.0` for the LAN), with HTTP Range so the browser can seek. Only files
named in the audio index are served. With `--token`, a request needs the token: once as a
`?token=` query parameter, which sets a cookie and redirects to the same URL without it, then
from the cookie.
"""

from __future__ import annotations

import argparse
from functools import partial
import hashlib
import hmac
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import secrets
import socket
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit
import wave

import numpy as np

from . import __version__
from .command import alias
from .presence_gate import GATE_THRESHOLDS, open_frames
from .sam_jobs import PRESENCE_FRAME_SAMPLES, SAMPLE_RATE, digest, load_job, presence_values, read_wave

PROMPT_KEYS = {"singing voice": "vocals_singing", "man singing": "vocals_man", "woman singing": "vocals_woman",
               "drums playing": "drums", "bass guitar playing": "bass"}
PROMPTS = {key: prompt for prompt, key in PROMPT_KEYS.items()}
FRAMES_PER_SECOND = SAMPLE_RATE // PRESENCE_FRAME_SAMPLES  # 25
EXPLORER_KIND = "harmonic.web-explorer.v1"


def second_db(samples: np.ndarray, seconds: int) -> list[float]:
    """RMS level per whole second in dBFS, floored at -90 (silence)."""
    x = np.asarray(samples, dtype=np.float64)
    out = []
    for i in range(seconds):
        part = x[i * SAMPLE_RATE:(i + 1) * SAMPLE_RATE]
        rms = float(np.sqrt(np.mean(part ** 2))) if len(part) else 0.0
        out.append(round(max(-90.0, 20 * math.log10(rms)), 1) if rms > 1e-12 else -90.0)
    return out


def second_means(frames: np.ndarray, seconds: int) -> list[float]:
    return [round(float(np.mean(frames[i * FRAMES_PER_SECOND:(i + 1) * FRAMES_PER_SECOND])), 3)
            if len(frames[i * FRAMES_PER_SECOND:(i + 1) * FRAMES_PER_SECOND]) else None for i in range(seconds)]


class AudioIndex:
    """Maps opaque ids to local WAV files; the server serves nothing else."""

    def __init__(self, cache: Path):
        self.cache, self.files = cache, {}

    def add(self, path: Path) -> str:
        path = path.resolve()
        key = hashlib.sha256(str(path).encode()).hexdigest()[:20] + ".wav"
        self.files[key] = str(path)
        return f"audio/{key}"

    def cached_pcm16(self, name: str, source_key: str, mono: "np.ndarray | callable") -> str:
        """Write (once) a 16-bit mono WAV for audio that has no WAV on disk, such as job inputs."""
        self.cache.mkdir(parents=True, exist_ok=True)
        path, stamp = self.cache / f"{name}.wav", self.cache / f"{name}.source"
        if not (path.exists() and stamp.exists() and stamp.read_text() == source_key):
            samples = mono() if callable(mono) else mono
            peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
            gain = 1.0 if peak <= 0.999 else 0.999 / peak
            tmp = path.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(SAMPLE_RATE)
                handle.writeframes(np.clip(np.round(np.asarray(samples) * gain * 32767), -32768, 32767)
                                   .astype("<i2").tobytes())
            tmp.replace(path)
            stamp.write_text(source_key)
        return self.add(path)


def build_musdb(run: Path, audio: AudioIndex, log=print) -> tuple[list[dict], dict]:
    from . import sam_musdb as musdb
    prepared, results = run / "prepared", run / "output" / "results"
    manifest = musdb.load_manifest(prepared)
    selection = json.loads((run / "selection.json").read_text())
    names = {musdb.slug(name): name for name in selection["reasons"]}
    windows = musdb.presence_windows(prepared, results, musdb.load_groups(run / "selection.json"))
    analysis = json.loads((run / "analysis.json").read_text())
    context_path = run / "scores-context.json"
    context = json.loads(context_path.read_text()) if context_path.exists() else {}
    by_job: dict = {}
    for row in windows:
        by_job.setdefault(row["job"], {}).setdefault(row["target"], []).append(row)
    tracks: dict = {}
    for job, meta in manifest["jobs"].items():
        seconds = meta["sample_count"] // SAMPLE_RATE
        job_file = prepared / "jobs" / job / "job.json"
        score = json.loads((run / "scores" / f"{job}.json").read_text())
        input_url = audio.cached_pcm16(f"musdb-{job}-input", digest(job_file),
                                       lambda: load_job(job_file)[1].mean(axis=1).astype(np.float64))
        input_mono = read_wave_any(Path(audio.files[input_url.split("/")[-1]]))
        entry = {"job": job, "case": meta["case"], "start": meta["start_sample"] / SAMPLE_RATE, "seconds": seconds,
                 "input_db": second_db(input_mono, seconds), "stems": score["stems"], "prompts": {},
                 "audio": {"input": input_url}}
        for key, rows in by_job.get(job, {}).items():
            target_path, residual_path = results / job / f"{key}-target.wav", results / job / f"{key}-residual.wav"
            target, residual = read_wave(target_path), read_wave(residual_path)
            scored = score["targets"][key]
            gains = {(w["start_sample"] - meta["start_sample"]) // SAMPLE_RATE: round(w["target_gain"], 3)
                     for w in scored.get("windows", []) if w.get("target_gain") is not None}
            entry["prompts"][key] = {
                "p": [round(r["mean_probability"], 3) for r in rows], "truth": [int(r["present"]) for r in rows],
                "gain": [gains.get(i) for i in range(seconds)],
                "target_db": second_db(target, seconds), "residual_db": second_db(residual, seconds),
                "target_over_input": round(scored["target_over_input_rms"], 3),
                "audio": {"target": audio.add(target_path), "residual": audio.add(residual_path)}}
        track = tracks.setdefault(meta["track"], {
            "id": meta["track"], "name": names.get(meta["track"], meta["track"]),
            "group": selection["reasons"].get(names.get(meta["track"], ""), ""), "kind": "musdb", "jobs": []})
        track["jobs"].append(entry)
        log(f"musdb {job}")
    extras = {"analysis": analysis, "context_scores": context,
              "thresholds": {key: analysis["presence"][key]["best"]["threshold"]
                             for key in analysis["presence"] if key in PROMPTS}}
    return sorted(tracks.values(), key=lambda t: t["name"].lower()), extras


def read_wave_any(path: Path) -> np.ndarray:
    """Read a 16-bit PCM cache WAV as float64 in [-1, 1]."""
    with wave.open(str(path), "rb") as handle:
        return np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2").astype(np.float64) / 32767


def build_song(repo: Path, song: dict, audio: AudioIndex, log=print) -> dict | None:
    from .analysis import decode_audio
    from .sam_chunks import overlap_disagreement
    source = repo / song["audio"]
    if not source.exists():
        log(f"skip song {song['id']}: {source} is missing")
        return None
    mix_url = audio.cached_pcm16(f"song-{song['id']}-mix", digest(source),
                                 lambda: decode_audio(source).mean(axis=1).astype(np.float64))
    mix = read_wave_any(Path(audio.files[mix_url.split("/")[-1]]))
    seconds = int(math.ceil(len(mix) / SAMPLE_RATE))
    mix_rms = float(np.sqrt(np.mean(mix ** 2))) or 1.0
    track = {"id": song["id"], "name": song["name"], "group": "full song (no reference stems)", "kind": "song",
             "seconds": seconds, "input_db": second_db(mix, seconds), "audio": {"input": mix_url}, "versions": []}
    for version in song["versions"]:
        stitched = repo / version["stitched"]
        if not (stitched / "report.json").exists():
            log(f"skip version {version['label']}: {stitched} is missing")
            continue
        report = json.loads((stitched / "report.json").read_text())
        chunking = report["chunking"]
        item = {"label": version["label"], "chunk_seconds": chunking["chunk_samples"] / SAMPLE_RATE,
                "overlap_seconds": chunking["overlap_samples"] / SAMPLE_RATE, "prompts": {}}
        for name, pair in report["pairs"].items():
            key = PROMPT_KEYS.get(pair["description"])
            if key is None:
                continue
            target_path, residual_path = stitched / f"{name}-target.wav", stitched / f"{name}-residual.wav"
            target = read_wave(target_path)
            data = {"target_db": second_db(target, seconds), "residual_db": second_db(read_wave(residual_path), seconds),
                    "target_over_input": round(float(np.sqrt(np.mean(target.astype(np.float64) ** 2))) / mix_rms, 3),
                    "audio": {"target": audio.add(target_path), "residual": audio.add(residual_path)}}
            if "presence" in pair:
                frames = presence_values(pair["presence"], report["sample_count"])
                data["p"] = second_means(frames, seconds)
                if pair["description"] in GATE_THRESHOLDS:
                    state = open_frames(frames, GATE_THRESHOLDS[pair["description"]])
                    data["gate"] = [int(v >= 0.5) if v is not None else 0 for v in second_means(state, seconds)]
            if version.get("plan") and version.get("results") and (repo / version["results"]).exists():
                bleed = overlap_disagreement(repo / version["plan"], repo / version["results"], name)
                data["overlaps"] = [{"at": round(r["song_seconds"], 2), **{k: round(r[k], 3) for k in
                                     ("bass", "low_mid", "vocal", "high")}} for r in bleed["overlaps"]]
            item["prompts"][key] = data
        track["versions"].append(item)
        log(f"song {song['id']} {version['label']}: {', '.join(item['prompts'])}")
    return track


def build(repo: Path, sources: Path, output: Path, log=print) -> Path:
    config = json.loads(sources.read_text())
    audio = AudioIndex(output / "cache")
    tracks, extras = [], {"analysis": None, "context_scores": {}, "thresholds": {}}
    for song in config.get("songs", []):
        built = build_song(repo, song, audio, log)
        if built:
            tracks.append(built)
    for entry in config.get("musdb", []):
        run = repo / entry["run"]
        if not (run / "analysis.json").exists():
            log(f"skip MUSDB run {run}: no analysis.json")
            continue
        musdb_tracks, extras = build_musdb(run, audio, log)
        tracks += musdb_tracks
    thresholds = {key: extras["thresholds"].get(key, GATE_THRESHOLDS.get(prompt, 0.36)) for key, prompt in PROMPTS.items()}
    data = {"kind": EXPLORER_KIND, "app_version": __version__, "prompts": PROMPTS, "thresholds": thresholds,
            "gate_thresholds": {key: GATE_THRESHOLDS.get(prompt) for key, prompt in PROMPTS.items()},
            "analysis": extras["analysis"], "context_scores": extras["context_scores"], "tracks": tracks}
    (output / "data").mkdir(parents=True, exist_ok=True)
    target = output / "data" / "explorer.json"
    target.write_text(json.dumps(data, separators=(",", ":")))
    (output / "audio-index.json").write_text(json.dumps(audio.files, indent=1) + "\n")
    log(f"🟢 Saved explorer data: {target} ({len(tracks)} tracks, {len(audio.files)} audio files)")
    return target


TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
         ".svg": "image/svg+xml", ".wav": "audio/wav", ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2"}
RANGE = re.compile(r"bytes=(\d*)-(\d*)$")
# Safe in a URL and a cookie without quoting.
TOKEN = re.compile(r"[A-Za-z0-9._~-]{8,128}$")
DENIED = (b"<!doctype html><title>Harmonic</title><p>This Harmonic server needs its access token. "
          b"Open the URL that <code>harmonic web serve</code> printed.</p>\n")


def access_token(value: str | None) -> str | None:
    """The token to require: None for none, a new random one for "auto", else the value checked."""
    if value is None or value == "":
        return None
    if value == "auto":
        return secrets.token_urlsafe(18)
    if not TOKEN.match(value):
        raise ValueError("--token needs 8-128 letters, digits or . _ ~ - (or auto)")
    return value


class Handler(SimpleHTTPRequestHandler):
    """Serves the built app, /data/explorer.json and indexed /audio/<id>.wav with byte ranges."""

    def __init__(self, *args, app: Path, output: Path, token: str | None = None, **kwargs):
        self.app, self.output, self.token = app, output, token
        index = output / "audio-index.json"
        self.audio = json.loads(index.read_text()) if index.exists() else {}
        super().__init__(*args, directory=str(app), **kwargs)

    def log_message(self, format, *args):  # quiet: one line per error only
        if args and str(args[1]).startswith(("4", "5")):
            sys.stderr.write(f"{self.address_string()} {format % args}\n")

    def resolve(self) -> Path | None:
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path.startswith("/audio/"):
            key = path[len("/audio/"):]
            return Path(self.audio[key]) if key in self.audio else None
        if path == "/data/explorer.json":
            return self.output / "data" / "explorer.json"
        relative = path.lstrip("/") or "index.html"
        candidate = (self.app / relative).resolve()
        if not candidate.is_relative_to(self.app.resolve()):
            return None
        return candidate if candidate.is_file() else self.app / "index.html"

    def send_file(self, head: bool) -> None:
        path = self.resolve()
        if path is None or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        size = path.stat().st_size
        start, end, status = 0, size - 1, HTTPStatus.OK
        requested = self.headers.get("Range")
        if requested:
            match = RANGE.match(requested.strip())
            if not match or (not match.group(1) and not match.group(2)):
                self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                return
            if match.group(1):
                start = int(match.group(1))
                end = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
            else:
                start = max(0, size - int(match.group(2)))
            if start > end or start >= size:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = HTTPStatus.PARTIAL_CONTENT
        self.send_response(status)
        self.send_header("Content-Type", TYPES.get(path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head:
            return
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = end - start + 1
            while remaining:
                block = handle.read(min(1 << 20, remaining))
                if not block:
                    break
                try:
                    self.wfile.write(block)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(block)

    @staticmethod
    def same(given: str, token: str) -> bool:
        return hmac.compare_digest(given.encode(), token.encode())

    def admitted(self, head: bool) -> bool:
        """Whether the request may be served; when not, the answer (redirect or 401) is already sent."""
        if self.token is None:
            return True
        # Cookies are not kept apart by port: one name per port lets several servers run.
        name = f"harmonic_token_{self.server.server_address[1]}"
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get(name)
        except CookieError:
            morsel = None
        if morsel is not None and self.same(morsel.value, self.token):
            return True
        parts = urlsplit(self.path)
        query = parse_qsl(parts.query, keep_blank_values=True)
        given = [value for key, value in query if key == "token"]
        if given and self.same(given[-1], self.token):
            rest = urlencode([(key, value) for key, value in query if key != "token"])
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", (parts.path or "/") + (f"?{rest}" if rest else ""))
            self.send_header("Set-Cookie", f"{name}={self.token}; Path=/; HttpOnly; SameSite=Lax")
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return False
        self.send_response(HTTPStatus.UNAUTHORIZED)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(DENIED)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head:
            self.wfile.write(DENIED)
        return False

    def do_GET(self):
        if self.admitted(head=False):
            self.send_file(head=False)

    def do_HEAD(self):
        if self.admitted(head=True):
            self.send_file(head=True)


def make_server(app: Path, output: Path, host: str = "127.0.0.1", port: int = 8888,
                token: str | None = None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), partial(Handler, app=app.resolve(), output=output.resolve(), token=token))


def lan_address() -> str | None:
    """This computer's address on its default route, or None when it has none (nothing is sent)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # TEST-NET-1: selects a route without sending a packet
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if address.startswith("127.") or address == "0.0.0.0" else address


def server_urls(host: str, port: int, lan: str | None = None, token: str | None = None) -> list[str]:
    """URLs to open for a server bound to host: wildcard binds list localhost and the LAN address."""
    suffix = f"?token={token}" if token else ""
    if host in ("0.0.0.0", "", "::"):
        urls = [f"http://127.0.0.1:{port}/"] + ([f"http://{lan}:{port}/"] if lan else [])
    else:
        urls = [f"http://[{host}]:{port}/" if ":" in host else f"http://{host}:{port}/"]
    return [url + suffix for url in urls]


# harmonic-web is `harmonic web` (its options are in cli_spec.py).
main = alias("web")


def run(arguments: argparse.Namespace) -> int:
    try:
        if arguments.command == "build":
            build(Path.cwd(), arguments.sources, arguments.output)
            return 0
        if not (arguments.app / "index.html").exists():
            raise ValueError(f"No built app at {arguments.app}; run `just web-build` first")
        if not (arguments.output / "data" / "explorer.json").exists():
            print(f"🟡 No explorer data in {arguments.output}; the wiki works, the explorer will be empty", file=sys.stderr)
        token = access_token(arguments.token)
        server = make_server(arguments.app, arguments.output, arguments.host, arguments.port, token)
        port = server.server_address[1]
        urls = server_urls(arguments.host, port, lan_address() if arguments.host in ("0.0.0.0", "", "::") else None,
                           token)
        print(f"🟢 Harmonic web interface on {urls[0]} (Ctrl-C to stop)")
        for url in urls[1:]:
            print(f"   On the LAN: {url}" + ("" if token else
                  " (no authentication: anyone on this network can open it; --token=auto requires one)"))
        if arguments.host == "127.0.0.1":
            print(f"   From another computer: just web host=0.0.0.0, or ssh -L {port}:127.0.0.1:{port} <this host>")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    except (OSError, ValueError) as error:
        print(f"🔴 harmonic-web: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
