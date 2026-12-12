"""Write (or with --check, verify) the files generated from cli_spec.py.

share/ holds the man page and the zsh and bash completions; README.md holds the top-level help
between the harmonic-usage markers. `just help-files` writes them; the tests run --check.
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from harmonic_analysis.helpfmt import bash, manpage, readme_usage, zsh  # noqa: E402

START, END = "<!-- harmonic-usage: start (just help-files) -->", "<!-- harmonic-usage: end -->"


def expected() -> dict[Path, str]:
    readme = ROOT / "README.md"
    text = readme.read_text()
    if START not in text or END not in text:
        raise SystemExit(f"README.md lacks the {START} ... {END} markers")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    block = f"{START}\n\n```text\n{readme_usage()}```\n\n{END}"
    return {
        ROOT / "share/man/man1/harmonic.1": manpage(),
        ROOT / "share/zsh/site-functions/_harmonic": zsh(),
        ROOT / "share/bash-completion/completions/harmonic": bash(),
        readme: head + block + tail,
    }


def main() -> int:
    check = sys.argv[1:] == ["--check"]
    stale = []
    for path, content in expected().items():
        current = path.read_text() if path.exists() else None
        if current == content:
            continue
        stale.append(path.relative_to(ROOT))
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    if check and stale:
        print("Out of date (run just help-files): " + ", ".join(map(str, stale)), file=sys.stderr)
        return 1
    for path in stale:
        print(f"🟢 Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
