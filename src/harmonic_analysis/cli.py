from __future__ import annotations

import argparse
import sys

from .analysis import analyze
from .command import alias

# harmonic-analyze and `python -m harmonic_analysis` are `harmonic analyze` (options: cli_spec.py).
main = alias("analyze")


def run(arguments: argparse.Namespace) -> int:
    try:
        manifest = analyze(arguments.audio, arguments.output, show_progress=True)
    except (OSError, ValueError) as error:
        print(f"🔴 harmonic-analyze: {error}", file=sys.stderr)
        return 1
    print(f"🟢 Saved {manifest}")
    return 0
