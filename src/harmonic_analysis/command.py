"""`harmonic`: one command for the analyzer, catalog, SAM tools, web interface and player.

Help, version, completion and man page output come from cli_spec without importing the tool
modules (numpy alone takes about 0.4 s), so they stay fast and need no data, config or network.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

from . import __version__
from .cli_spec import NAME, PLAYER, ROOT, TOPICS, build_parser, find, resolve

RUNNERS = {"analyze": "cli", "calibrate": "calibrate", "catalog": "catalog", "lyrics": "lyrics", "play": "play",
           "presets": "presets", "sam": "sam_cli", "stem-fission": "stem_fission",
           "web": "web"}


def error(message: str, status: int = 2) -> int:
    print(f"{NAME}: {message}", file=sys.stderr)
    return status


def show_help(words: list[str]) -> int:
    from .helpfmt import render, render_topic
    if not words:
        sys.stdout.write(render(ROOT))
        return 0
    command = find(" ".join(words))
    if command is not None:
        sys.stdout.write(render(command))
        return 0
    if len(words) == 1 and words[0] in TOPICS:
        sys.stdout.write(render_topic(TOPICS[words[0]]))
        return 0
    return error(f"no command or topic {' '.join(words)!r} ({NAME} --help lists the commands, "
                 f"{NAME} help completion the topics)")


def player_binary() -> Path:
    if os.environ.get("HARMONIC_PLAYER"):
        return Path(os.environ["HARMONIC_PLAYER"])
    checkout = Path(__file__).resolve().parents[2] / "build" / "harmonic-player"
    if checkout.is_file():
        return checkout
    found = shutil.which("harmonic-player")
    return Path(found) if found else checkout


def player_arguments(words: list[str]) -> list[str]:
    """The native player takes `--switch VALUE`; split the `--switch=VALUE` form help shows."""
    valued = {switch.long for switch in PLAYER.switches if switch.value}
    out: list[str] = []
    for index, word in enumerate(words):
        if word == "--":
            return out + words[index + 1:]
        name, equals, value = word.partition("=")
        out += [name, value] if equals and name in valued else [word]
    return out


def preset_warning(arguments: list[str]) -> str | None:
    """A warning when --preset names a preset measured over the GPU budget (harmonic presets budget)."""
    if "--preset" not in arguments or arguments.index("--preset") + 1 >= len(arguments):
        return None
    preset = Path(arguments[arguments.index("--preset") + 1]).expanduser()
    try:
        from .presets import FITS_MS, HEAVY_MS, cost, preset_tier
        record = preset_tier(preset)
    except (OSError, ValueError):
        return None  # a warning must never stop playback
    if record is None or record["tier"] == "fits":
        return None
    value = cost(record)
    if record["tier"] == "failed":
        return f"{preset.name} failed its GPU measurement ({record['status']}); it may not play"
    return (f"{preset.name} costs {value:.1f} ms a frame at 1920x1080 on {record['gl_renderer']} "
            f"({record['tier']}: the budget is {FITS_MS:g} ms; over {HEAVY_MS:g} ms is excluded)")


def run_player(words: list[str]) -> int:
    binary = player_binary()
    if not binary.is_file():
        return error(f"no player at {binary}; run `just build` or set HARMONIC_PLAYER", 1)
    warning = preset_warning(player_arguments(words))
    if warning:
        print(f"🟡 {warning}", file=sys.stderr)
    sys.stdout.flush()
    os.execv(binary, [str(binary), *player_arguments(words)])
    return 1  # not reached


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    words = argv[:argv.index("--")] if "--" in argv else argv
    if not argv:
        return show_help([])
    if words and words[0] == "help":
        return show_help(["help"] if {"-h", "--help"} & set(words) else words[1:])
    if any(word in ("-h", "--help") for word in words):
        command, _ = resolve(words)
        return show_help(list(command.path[1:]))
    if any(word in ("-v", "--version") for word in words):
        print(f"{NAME} {__version__}")
        return 0
    tool = ROOT.child(argv[0])
    if tool is None:
        return error(f"unknown command {argv[0]!r} ({NAME} --help lists the commands)")
    rest = argv[1:]
    if tool.name == "completion":
        from .helpfmt import bash, zsh
        if rest not in (["zsh"], ["bash"]):
            return error("completion takes one shell: zsh or bash")
        sys.stdout.write(zsh() if rest == ["zsh"] else bash())
        return 0
    if tool.name == "manpage":
        if rest:
            return error("manpage takes no arguments")
        from .helpfmt import manpage
        sys.stdout.write(manpage())
        return 0
    if tool.name == "player":
        return run_player(rest)
    passed: list[str] = []
    if tool.name == "play" and "--" in rest:
        # Everything after -- is the player's, not a query word.
        rest, passed = rest[:rest.index("--")], rest[rest.index("--") + 1:]
    arguments = build_parser(tool).parse_args(rest)
    if tool.name == "play":
        arguments.player_arguments = player_arguments(passed)
    module = __import__(f"{__package__}.{RUNNERS[tool.name]}", fromlist=["run"])
    return module.run(arguments)


def alias(tool: str):
    """The entry point of a harmonic-TOOL command: harmonic TOOL with the same arguments."""
    def entry(argv: list[str] | None = None) -> int:
        return main([tool, *(sys.argv[1:] if argv is None else argv)])
    return entry


# The harmonic-TOOL entry points (pyproject.toml): no tool module is imported for help or version.
harmonic_analyze, harmonic_catalog = alias("analyze"), alias("catalog")
harmonic_sam, harmonic_web = alias("sam"), alias("web")


if __name__ == "__main__":
    raise SystemExit(main())
