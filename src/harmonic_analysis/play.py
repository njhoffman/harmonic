"""`harmonic play`: find a recording in the local catalog and start the player on it.

Matching reads only the catalog (no hashing or decoding); the player verifies the source
checksum of the audio it is given against the bundle, so a changed file at a known path is
refused there.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import sys

from .catalog import display_title, list_tracks

SAMPLE_RATE = 48000


def search_text(track: dict) -> str:
    tags = {key.lower(): str(value) for key, value in track["tags"].items()}
    names = [Path(item["path"]).stem for item in track["locations"]]
    return " ".join([*(tags.get(key, "") for key in ("artist", "album_artist", "title", "album")), *names]).lower()


def matches(tracks: list[dict], query: list[str]) -> list[dict]:
    """Recordings whose tags or file names contain every query word (case ignored)."""
    words = [word.lower() for word in query]
    return [track for track in tracks if all(word in search_text(track) for word in words)]


def playable(track: dict) -> tuple[Path, Path]:
    """The newest bundle and the first audio path that exist; ValueError when either is missing."""
    bundles = [Path(item["manifest_path"]) for item in reversed(track["bundles"])
               if Path(item["manifest_path"]).is_file()]
    audio = [Path(item["path"]) for item in track["locations"] if Path(item["path"]).is_file()]
    title = display_title(track)
    if not bundles:
        raise ValueError(f"{title}: none of its bundles exist any more; import it again with harmonic catalog import")
    if not audio:
        raise ValueError(f"{title}: the audio is missing at every known path; harmonic catalog import its new location")
    return bundles[0], audio[0]


def label(track: dict) -> str:
    seconds = track["sample_count"] / SAMPLE_RATE
    return f"{display_title(track)}  ({int(seconds // 60)}:{int(seconds % 60):02d})  {track['source_sha256'][:12]}"


def choose(candidates: list[dict]) -> list[dict]:
    """The recordings picked with fzf (Tab marks several), in list order; empty when cancelled."""
    lines = "\n".join(f"{index}\t{label(track)}" for index, track in enumerate(candidates))
    result = subprocess.run(["fzf", "--delimiter=\t", "--with-nth=2..", "--prompt=play> ", "--multi",
                             "--header=Enter plays; Tab marks several to play in turn"],
                            input=lines, text=True, stdout=subprocess.PIPE)
    if result.returncode != 0:
        return []
    picked = sorted({int(line.split("\t", 1)[0]) for line in result.stdout.splitlines() if line.strip()})
    return [candidates[index] for index in picked]


def interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty() and shutil.which("fzf") is not None


# harmonic play (its options are in cli_spec.py).
def run(arguments: argparse.Namespace) -> int:
    try:
        candidates = matches(list_tracks(arguments.database), arguments.query or [])
        if not candidates:
            raise ValueError(f"no recording in {arguments.database} matches {' '.join(arguments.query or [])!r} "
                             "(harmonic catalog list shows them)")
        if "--audio" in arguments.player_arguments:
            raise ValueError("harmonic play gives the player each recording's --audio itself")
        if len(candidates) > 1 and not arguments.all:
            if not interactive():
                print(f"🟡 {len(candidates)} recordings match; add words to choose one, or --all to play "
                      "them in turn:", file=sys.stderr)
                for track in candidates:
                    print(f"   {label(track)}", file=sys.stderr)
                return 2
            candidates = choose(candidates)
            if not candidates:
                return 130
        # A list skips a recording whose files are gone; a single recording is an error.
        words, chosen = [], []
        for track in candidates:
            try:
                bundle, audio = playable(track)
            except ValueError as error:
                if len(candidates) == 1:
                    raise
                print(f"🟡 Skipping {error}", file=sys.stderr)
                continue
            words += [str(bundle), "--audio", str(audio)]
            chosen.append(track)
        if not chosen:
            raise ValueError("none of the matching recordings can be played")
        words += arguments.player_arguments
        if arguments.dry_run:
            print(shlex.join(["harmonic", "player", *words]))
            return 0
        from .command import run_player
        for number, track in enumerate(chosen, 1):
            print(f"🔵 {f'{number}. ' if len(chosen) > 1 else ''}{label(track)}", file=sys.stderr)
        return run_player(words)
    except (OSError, ValueError) as error:
        print(f"🔴 harmonic play: {error}", file=sys.stderr)
        return 1
    except sqlite3.Error as error:  # no catalog yet, or not a catalog
        print(f"🔴 harmonic play: {arguments.database}: {error}", file=sys.stderr)
        return 1
