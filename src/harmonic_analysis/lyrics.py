"""Line-timed lyrics from local LRC files, kept beside (never inside) the immutable bundles.

A lyrics file is `harmonic.lyrics.v1` JSON named by the recording's source-file SHA-256, so every
bundle made from that recording (mix or SAM) finds the same lyrics. It keeps what the LRC said
(`source`, `lines`) apart from the owner's timing correction (`correction`), so an imported
observation and a user adjustment stay distinguishable. Times are samples on the 48 kHz timebase
the bundles use. The native player reads the same file (native/src/lyrics.cpp) and writes only
`correction`.

`fetch` is the one command that uses the network: it asks LRCLIB (lrclib.net) for a recording's
synced lyrics by artist, title, album and duration, only when run. LRCLIB states no license for
its lyrics, so fetched lyrics are for personal use.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import __version__

KIND = "harmonic.lyrics.v1"
SAMPLE_RATE = 48000
MAX_CORRECTION_MS = 30000
LENGTH_TOLERANCE_SECONDS = 2.0

_TIME = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_TAG = re.compile(r"^\[([A-Za-z#]+):(.*)\]$")
_WORD = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")
_HASH = re.compile(r"[0-9a-f]{64}")

LRCLIB_URL = "https://lrclib.net"
LRCLIB_TIMEOUT_SECONDS = 15
# LRCLIB matches a duration within this many seconds of its own record.
LRCLIB_DURATION_TOLERANCE = 2


def lyrics_dir() -> Path:
    """HARMONIC_LYRICS_DIR, else $XDG_DATA_HOME/harmonic/lyrics, else ~/.local/share/harmonic/lyrics."""
    if os.environ.get("HARMONIC_LYRICS_DIR"):
        return Path(os.environ["HARMONIC_LYRICS_DIR"])
    data = os.environ.get("XDG_DATA_HOME", "")
    if data and Path(data).is_absolute():
        return Path(data) / "harmonic" / "lyrics"
    return Path.home() / ".local" / "share" / "harmonic" / "lyrics"


def lyrics_path(source_sha256: str, directory: Path | None = None) -> Path:
    if not _HASH.fullmatch(source_sha256):
        raise ValueError(f"Not a source SHA-256: {source_sha256!r}")
    return (directory or lyrics_dir()) / f"{source_sha256}.json"


def _milliseconds(minutes: str, seconds: str, fraction: str | None) -> int:
    if int(seconds) >= 60:
        raise ValueError(f"Seconds out of range in [{minutes}:{seconds}]")
    # One digit is tenths, two hundredths, three milliseconds.
    return int(minutes) * 60000 + int(seconds) * 1000 + (int(fraction.ljust(3, "0")) if fraction else 0)


def parse_lrc(text: str) -> dict:
    """The timed entries and tags of an LRC file.

    A line with several timestamps yields one entry per timestamp (repeated choruses). A timestamp
    with no text is kept as an empty entry: it ends the line before it. Word timing (`<mm:ss.xx>`)
    is removed and reported. The `[offset:]` tag is returned, not applied.
    """
    entries, tags, untimed, word_timing = [], {}, 0, False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        times, position = [], 0
        while match := _TIME.match(line, position):
            times.append(_milliseconds(*match.groups()))
            position = match.end()
        if times:
            body = line[position:]
            if _WORD.search(body):
                word_timing = True
                body = _WORD.sub("", body)
            body = " ".join(body.split())
            entries += [(time, body) for time in times]
        elif tag := _TAG.match(line):
            tags[tag.group(1).lower()] = tag.group(2).strip()
        else:
            untimed += 1
    offset = 0
    if "offset" in tags:
        try:
            offset = int(tags["offset"])
        except ValueError:
            raise ValueError(f"[offset:{tags['offset']}] is not a whole number of milliseconds") from None
    return {"entries": entries, "tags": tags, "offset_ms": offset, "untimed_lines": untimed,
            "word_timing": word_timing}


def _length_seconds(value: str) -> float | None:
    match = re.fullmatch(r"(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?", value.strip())
    return _milliseconds(*match.groups()) / 1000 if match else None


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(lrc: Path, source_sha256: str, sample_count: int) -> dict:
    """A lyrics document for one recording from an LRC file; ValueError when it cannot fit it."""
    from .analysis import sha256_file
    try:
        text = lrc.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{lrc} is not UTF-8; convert it first (iconv -f WINDOWS-1252 -t UTF-8)") from None
    return build_text(text, str(lrc), {"format": "lrc", "path": str(lrc.resolve()), "sha256": sha256_file(lrc)},
                      source_sha256, sample_count)


def build_text(text: str, label: str, source: dict, source_sha256: str, sample_count: int,
               tags: dict | None = None) -> dict:
    """A lyrics document from LRC text. `source` says where it came from; `tags` fill in tags it lacks."""
    parsed = parse_lrc(text)
    parsed["tags"] = {**(tags or {}), **parsed["tags"]}
    if not any(body for _, body in parsed["entries"]):
        raise ValueError(f"{label} has no timed lines (lyrics without timing are not supported yet)")
    warnings = []
    # [offset:+N] makes the lyrics appear N ms sooner (the LRC convention).
    shifted = [(time - parsed["offset_ms"], body) for time, body in parsed["entries"]]
    if any(time < 0 for time, _ in shifted):
        warnings.append("Lines before 0:00 after the [offset:] tag start at 0:00")
    shifted = sorted(((max(0, time), body) for time, body in shifted), key=lambda item: item[0])
    duration = sample_count / SAMPLE_RATE
    late = [time for time, _ in shifted if time * (SAMPLE_RATE // 1000) >= sample_count]
    if late:
        raise ValueError(f"{label} has a line at {late[0] / 1000:.2f} s, past the end of the recording "
                         f"({duration:.2f} s): is it for another recording or edit?")
    length = _length_seconds(parsed["tags"].get("length", ""))
    if length is not None and abs(length - duration) > LENGTH_TOLERANCE_SECONDS:
        warnings.append(f"[length:{parsed['tags']['length']}] differs from the recording ({duration:.2f} s); "
                        "the lyrics may be for another edit")
    lines = []
    for index, (time, body) in enumerate(shifted):
        if not body:
            continue
        start = time * (SAMPLE_RATE // 1000)
        later = [other for other, _ in shifted[index + 1:] if other > time]
        end = later[0] * (SAMPLE_RATE // 1000) if later else sample_count
        lines.append({"start_sample": start, "end_sample": end, "text": body})
    return {
        "kind": KIND,
        "recording": {"source_sha256": source_sha256, "sample_count": sample_count, "sample_rate": SAMPLE_RATE},
        "source": {**source, "tags": parsed["tags"], "offset_ms": parsed["offset_ms"],
                   "word_timing": parsed["word_timing"], "untimed_lines": parsed["untimed_lines"],
                   "imported": _now(), "harmonic_version": __version__},
        "lines": lines,
        "correction": {"offset_ms": 0, "set": None},
        "warnings": warnings,
    }


def validate(document: dict, source_sha256: str | None = None, sample_count: int | None = None) -> dict:
    """The document when it is a well-formed lyrics file (for that recording); ValueError otherwise.

    The native player (native/src/lyrics.cpp) makes the same checks against the bundle it plays.
    """
    try:
        if document.get("kind") != KIND:
            raise ValueError(f"expected kind {KIND}")
        recording = document["recording"]
        if source_sha256 is not None and recording["source_sha256"] != source_sha256:
            raise ValueError("it belongs to another recording")
        count = recording["sample_count"]
        if type(count) is not int or count <= 0 or recording["sample_rate"] != SAMPLE_RATE:
            raise ValueError("bad recording sample count or rate")
        if sample_count is not None and count != sample_count:
            raise ValueError("its sample count differs from the recording")
        previous = 0
        for line in document["lines"]:
            start, end = line["start_sample"], line["end_sample"]
            if (type(start) is not int or type(end) is not int or not 0 <= start < end <= count
                    or start < previous or not isinstance(line["text"], str) or not line["text"]):
                raise ValueError(f"bad line {line!r}")
            previous = start
        offset = document["correction"]["offset_ms"]
        if not isinstance(offset, (int, float)) or isinstance(offset, bool) or abs(offset) > MAX_CORRECTION_MS:
            raise ValueError(f"correction offset_ms must be a number within +/-{MAX_CORRECTION_MS}")
    except (KeyError, TypeError) as error:
        raise ValueError(f"missing or malformed field {error}") from None
    return document


def load(path: Path, source_sha256: str | None = None, sample_count: int | None = None) -> dict:
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")), source_sha256, sample_count)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not JSON ({error})") from None
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None


def write(document: dict, path: Path) -> Path:
    validate(document)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)
    return path


def import_lrc(lrc: Path, source_sha256: str, sample_count: int, *, replace: bool = False,
               directory: Path | None = None) -> dict:
    """Write the lyrics file for a recording. An existing one is kept unless replace is set; replacing
    drops its correction, which belonged to the old timing."""
    return _store(lambda: build(lrc, source_sha256, sample_count), source_sha256, replace, directory, "import")


def _store(make, source_sha256: str, replace: bool, directory: Path | None, verb: str) -> dict:
    path = lyrics_path(source_sha256, directory)
    previous, existed = None, path.exists()
    if existed:
        if not replace:
            raise ValueError(f"{path} exists; pass --replace to {verb} over it")
        try:
            previous = load(path)["correction"]["offset_ms"]
        except ValueError:
            previous = None
    document = make()
    write(document, path)
    return {"status": "replaced" if existed else "imported", "path": str(path),
            "lines": len(document["lines"]), "warnings": document["warnings"], "dropped_offset_ms": previous}


def set_offset(path: Path, offset_ms: float) -> dict:
    if not abs(offset_ms) <= MAX_CORRECTION_MS:
        raise ValueError(f"Offset must be within +/-{MAX_CORRECTION_MS} ms")
    document = load(path)
    document["correction"] = {"offset_ms": round(offset_ms, 1), "set": _now()}
    write(document, path)
    return document


def import_sidecar(audio: Path, source_sha256: str, sample_count: int, directory: Path | None = None) -> dict | None:
    """Import `Track.lrc` beside `Track.mp3` when there is one; never raises (catalog imports go on)."""
    lrc = audio.with_suffix(".lrc")
    if not lrc.is_file():
        return None
    try:
        path = lyrics_path(source_sha256, directory)
        if path.exists():
            from .analysis import sha256_file
            existing = load(path)
            same = existing["source"].get("sha256") == sha256_file(lrc)
            return {"status": "kept" if same else "skipped", "path": str(path), "lrc": str(lrc),
                    "message": "" if same else
                    f"other lyrics are already imported; harmonic lyrics import --replace uses {lrc.name}"}
        result = import_lrc(lrc, source_sha256, sample_count, directory=directory)
        return {**result, "lrc": str(lrc)}
    except (OSError, ValueError) as error:
        return {"status": "error", "lrc": str(lrc), "message": str(error)}


def recording(path: Path, *, need_samples: bool) -> tuple[str, int | None]:
    """The source SHA-256 (and, when asked, the decoded sample count) of a bundle or audio file."""
    manifest = path / "manifest.json" if path.is_dir() else path
    if manifest.suffix == ".json":
        try:
            data = json.loads(manifest.read_text())
            return data["source"]["sha256"], data["audio"]["sample_count"]
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError(f"{path} is not an analysis bundle or its manifest.json") from None
    if not path.is_file():
        raise ValueError(f"No such recording or bundle: {path}")
    from .analysis import decode_audio, sha256_file
    source = sha256_file(path)
    return source, len(decode_audio(path)) if need_samples else None


def recording_names(path: Path) -> dict:
    """Artist, title and album of a bundle or audio file: from its tags, else an "Artist - Title" file name."""
    manifest = path / "manifest.json" if path.is_dir() else path
    if manifest.suffix == ".json":
        try:
            source = json.loads(manifest.read_text())["source"]
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError(f"{path} is not an analysis bundle or its manifest.json") from None
        tags, name = source.get("tags") or {}, Path(source.get("path") or "").stem
    else:
        from .analysis import run_tool
        probed = json.loads(run_tool(["ffprobe", "-v", "error", "-show_format", "-of", "json", str(path)]))
        tags, name = probed.get("format", {}).get("tags", {}), path.stem
    tags = {str(key).lower(): str(value).strip() for key, value in tags.items()}
    names = {"artist": tags.get("artist") or tags.get("album_artist") or "", "title": tags.get("title") or "",
             "album": tags.get("album") or ""}
    if (not names["artist"] or not names["title"]) and " - " in name:
        artist, title = name.split(" - ", 1)
        names["artist"] = names["artist"] or artist.strip()
        names["title"] = names["title"] or title.strip()
    return names


def lrclib_request(names: dict, sample_count: int, base: str | None = None) -> str:
    """The LRCLIB lookup URL: artist, title, album (when known) and the duration in whole seconds."""
    query = {"artist_name": names["artist"], "track_name": names["title"]}
    if names.get("album"):
        query["album_name"] = names["album"]
    query["duration"] = round(sample_count / SAMPLE_RATE)
    root = (base or os.environ.get("HARMONIC_LRCLIB_URL") or LRCLIB_URL).rstrip("/")
    return f"{root}/api/get?{urlencode(query)}"


def lrclib_get(url: str) -> dict:
    """LRCLIB's record for the request, or ValueError saying why there is none."""
    # A generic client name: no homepage or address that would identify the owner.
    request = Request(url, headers={"User-Agent": f"harmonic/{__version__}", "Accept": "application/json"})
    try:
        with urlopen(request, timeout=LRCLIB_TIMEOUT_SECONDS) as response:
            body = response.read()
    except HTTPError as error:
        if error.code == 404:
            raise ValueError("LRCLIB has no lyrics for this artist, title and length "
                             f"(within {LRCLIB_DURATION_TOLERANCE} s); check the names or pass --album") from None
        wait = error.headers.get("Retry-After") if error.headers else None
        raise ValueError(f"LRCLIB answered {error.code} {error.reason}"
                         + (f"; retry after {wait} s" if wait else "")) from None
    except (URLError, TimeoutError, OSError, HTTPException) as error:  # HTTPException: cut off mid-answer
        raise ValueError(f"Cannot reach LRCLIB: {getattr(error, 'reason', error)}") from None
    try:
        record = json.loads(body)
    except ValueError:
        raise ValueError("LRCLIB sent something other than JSON") from None
    if not isinstance(record, dict):
        raise ValueError("LRCLIB sent an unexpected answer")
    return record


def fetch_lrclib(recording_path: Path, *, artist: str = "", title: str = "", album: str = "",
                 replace: bool = False, dry_run: bool = False, directory: Path | None = None) -> dict:
    """Fetch a recording's synced lyrics from LRCLIB into its lyrics file (only the request when dry_run)."""
    source_sha256, sample_count = recording(recording_path, need_samples=True)
    names = recording_names(recording_path)
    names.update({key: value for key, value in (("artist", artist), ("title", title), ("album", album)) if value})
    if not names["artist"] or not names["title"]:
        raise ValueError(f"No artist and title for {recording_path} in its tags or file name; "
                         "pass --artist and --title")
    url = lrclib_request(names, sample_count)
    if dry_run:
        return {"status": "dry-run", "url": url, **names}
    path = lyrics_path(source_sha256, directory)
    if path.exists() and not replace:  # refuse before asking the network
        raise ValueError(f"{path} exists; pass --replace to fetch over it")
    record = lrclib_get(url)
    if record.get("instrumental"):
        raise ValueError(f"LRCLIB lists {names['artist']} - {names['title']} as instrumental (no lyrics)")
    synced = record.get("syncedLyrics")
    if not isinstance(synced, str) or not synced.strip():
        raise ValueError("LRCLIB has only untimed lyrics for this recording (timed lines are needed)")
    tags = {key: str(record[field]) for key, field in (("ar", "artistName"), ("ti", "trackName"),
                                                         ("al", "albumName")) if record.get(field)}
    if isinstance(record.get("duration"), (int, float)):
        tags["length"] = _clock(record["duration"])
    source = {"format": "lrc", "provider": "lrclib", "url": url, "id": record.get("id"),
              "path": f"lrclib:{record.get('id')}", "sha256": hashlib.sha256(synced.encode("utf-8")).hexdigest()}
    result = _store(lambda: build_text(synced, "LRCLIB's lyrics", source, source_sha256, sample_count, tags),
                    source_sha256, replace, directory, "fetch")
    return {**result, "url": url, "id": record.get("id"), "artist": record.get("artistName"),
            "title": record.get("trackName"), "album": record.get("albumName")}


def _clock(seconds: float) -> str:
    """M:SS.cc, rounded before it is split so that 59.999 s is 1:00.00 and never 0:60.00."""
    minutes, hundredths = divmod(round(seconds * 100), 6000)
    return f"{minutes}:{hundredths / 100:05.2f}"


def _time(sample: int) -> str:
    return _clock(sample / SAMPLE_RATE)


# harmonic lyrics (its options are in cli_spec.py).
def run(arguments: argparse.Namespace) -> int:
    try:
        if arguments.command == "fetch":
            result = fetch_lrclib(arguments.recording, artist=arguments.artist or "", title=arguments.title or "",
                                  album=arguments.album or "", replace=arguments.replace, dry_run=arguments.dry_run)
            if arguments.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            elif result["status"] == "dry-run":
                print(f"🔵 Would ask LRCLIB: {result['url']}")
            else:
                print(f"🟢 {result['status'].capitalize()} {result['lines']} lines from LRCLIB "
                      f"({result['artist']} - {result['title']}) · {result['path']}")
                if result["dropped_offset_ms"]:
                    print(f"🟡 Dropped the previous correction of {result['dropped_offset_ms']:+g} ms")
                for warning in result["warnings"]:
                    print(f"🟡 {warning}")
            return 0
        if arguments.command == "import":
            source, samples = recording(arguments.recording, need_samples=True)
            result = import_lrc(arguments.lrc, source, samples, replace=arguments.replace)
            if arguments.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"🟢 {result['status'].capitalize()} {result['lines']} lines · {result['path']}")
                if result["dropped_offset_ms"]:
                    print(f"🟡 Dropped the previous correction of {result['dropped_offset_ms']:+g} ms")
                for warning in result["warnings"]:
                    print(f"🟡 {warning}")
            return 0
        source, samples = recording(arguments.recording, need_samples=False)
        path = lyrics_path(source)
        if not path.exists():
            raise ValueError(f"No lyrics for {source[:12]} ({path}); import them with harmonic lyrics import")
        if arguments.command == "offset":
            document = set_offset(path, arguments.ms)
            print(f"🟢 Lyrics offset {document['correction']['offset_ms']:+g} ms · {path}")
            return 0
        document = load(path, source, samples)
        if arguments.json:
            print(json.dumps({"path": str(path), **document}, indent=2, ensure_ascii=False))
            return 0
        tags, offset = document["source"]["tags"], document["correction"]["offset_ms"]
        title = " - ".join(tags[key] for key in ("ar", "ti") if tags.get(key)) or Path(document["source"]["path"]).name
        print(f"🔵 {title} · {len(document['lines'])} lines · offset {offset:+g} ms")
        print(f"   {path}")
        print(f"   from {document['source']['path']}")
        for warning in document["warnings"]:
            print(f"🟡 {warning}")
        for line in document["lines"]:
            print(f"  {_time(line['start_sample']):>8}  {line['text']}")
        return 0
    except (OSError, ValueError) as error:
        print(f"🔴 harmonic lyrics: {error}", file=sys.stderr)
        return 1
