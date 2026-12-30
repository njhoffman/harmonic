"""help-format v1: help pages, topics, completions and man page from cli_spec.py."""

import contextlib
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import unittest
import warnings

from harmonic_analysis import cli_spec, helpfmt
from harmonic_analysis.cli_spec import GLOBAL_SWITCHES, ROOT, TOPICS, build_parser, find
from harmonic_analysis.command import RUNNERS, main, player_arguments

REPO = Path(__file__).resolve().parents[1]
HARMONIC = [sys.executable, "-m", "harmonic_analysis.command"]
COMMANDS = list(ROOT.walk())


def run(*words, env=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    saved = dict(os.environ)
    os.environ.update({"NO_COLOR": "1", "COLUMNS": "80", **(env or {})})
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = main(list(words))
    finally:
        os.environ.clear()
        os.environ.update(saved)
    return status, stdout.getvalue(), stderr.getvalue()


def own_switches(command):
    return [switch for switch in command.switches if switch not in GLOBAL_SWITCHES]


class SpecTests(unittest.TestCase):
    def test_summaries_fit_line_one(self):
        for item in [*COMMANDS, *TOPICS.values()]:
            with self.subTest(item.name):
                self.assertLessEqual(len(item.summary), 70)
                self.assertFalse(item.summary.endswith("."))
                self.assertTrue(item.summary[0].isupper())

    def test_every_command_has_examples_that_name_it(self):
        for command in COMMANDS:
            with self.subTest(command.full_name):
                usages = helpfmt.usage(command)
                least = 1 if len(usages) == 1 and not own_switches(command) else 2
                self.assertGreaterEqual(len(command.examples), least)
                self.assertLessEqual(len(command.examples), 5)
                for line, explanation in command.examples:
                    self.assertTrue(line.startswith("harmonic "), line)
                    self.assertTrue(explanation and not explanation.endswith("."), explanation)
                    if command.path != ("harmonic",) and command.name not in ("help",):
                        self.assertTrue((line + " ").startswith(command.full_name + " "), line)

    def test_every_literal_value_has_a_topic(self):
        for command in COMMANDS:
            for value in helpfmt.topics_of(command):
                with self.subTest(command.full_name, value=value):
                    self.assertIn(value, TOPICS)
        for name in TOPICS:
            self.assertIsNone(find(name), f"topic {name} hides a command")
            self.assertIsNone(ROOT.child(name))

    def test_copied_defaults_match_the_modules(self):
        from harmonic_analysis import catalog, sam_benchmark, sam_chunks, sam_jobs
        self.assertEqual(cli_spec.DEFAULT_TARGETS, sam_jobs.DEFAULT_TARGETS)
        self.assertEqual(cli_spec.BENCHMARK_CASES, sam_benchmark.CASES)
        self.assertEqual(cli_spec.DEFAULT_CHUNK_SECONDS, sam_chunks.DEFAULT_CHUNK_SECONDS)
        self.assertEqual(cli_spec.DEFAULT_OVERLAP_SECONDS, sam_chunks.DEFAULT_OVERLAP_SECONDS)
        self.assertEqual(cli_spec.TEXT_REVISION, sam_chunks.TEXT_REVISION)
        self.assertEqual(Path(cli_spec.DEFAULT_DATABASE), catalog.DEFAULT_DATABASE)
        from harmonic_analysis import lyrics
        self.assertIn(str(lyrics.MAX_CORRECTION_MS), cli_spec.find("lyrics offset").arguments[1].help)

    def test_parsers_provide_every_option_the_tools_read(self):
        for tool, module in RUNNERS.items():
            parser = build_parser(ROOT.child(tool))
            dests = {"command"} | {action.dest for action in parser._actions}
            for sub in parser._subparsers._group_actions if parser._subparsers else ():
                for child in sub.choices.values():
                    dests |= {action.dest for action in child._actions}
            dests |= {"player_arguments"} if tool == "play" else set()  # set by command.main from words after --
            source = (REPO / "src/harmonic_analysis" / f"{module}.py").read_text()
            run_body = source[source.index("def run("):]
            with self.subTest(tool):
                self.assertLessEqual(set(re.findall(r"arguments\.(\w+)", run_body)), dests)

    def test_catalog_database_before_or_after_the_subcommand(self):
        parser = build_parser(ROOT.child("catalog"))
        self.assertEqual(str(parser.parse_args(["--database", "a", "list"]).database), "a")
        self.assertEqual(str(parser.parse_args(["list", "--database=b"]).database), "b")
        self.assertEqual(str(parser.parse_args(["list"]).database), cli_spec.DEFAULT_DATABASE)

    def test_player_switches_match_the_native_player(self):
        source = (REPO / "native/src/main.cpp").read_text()
        native = set(re.findall(r'argument == "(--[a-z-]+)"', source)) - {"--help", "--version"}
        self.assertEqual(native, {switch.long for switch in cli_spec.PLAYER.switches})
        valued = {switch.long for switch in cli_spec.PLAYER.switches if switch.value}
        usage = source[source.index("void usage()"):source.index("double numeric")]
        for long in native:
            with self.subTest(long):
                self.assertIn(long, usage)
                takes_value = re.search(rf'"\s+{re.escape(long)} [A-Z]', usage) is not None
                self.assertEqual(takes_value, long in valued)

    def test_player_receives_the_space_form(self):
        self.assertEqual(player_arguments(["b", "--view=preset", "--fullscreen", "--", "--x=y"]),
                         ["b", "--view", "preset", "--fullscreen", "--x=y"])


class PageTests(unittest.TestCase):
    def test_layout_of_every_page(self):
        order = list(helpfmt.SECTIONS)
        for command in COMMANDS:
            with self.subTest(command.full_name):
                text = helpfmt.render(command, 80, False)
                lines = text.splitlines()
                self.assertEqual(lines[0], f"{command.full_name} - {command.summary}")
                self.assertEqual(lines[1], "")
                headings = [line[:-1] for line in lines if re.fullmatch(r"[A-Z][a-z ]+:", line)]
                self.assertEqual(headings, sorted(headings, key=order.index))
                self.assertEqual(headings[0], "Usage")
                for number, line in enumerate(lines):
                    if line.endswith(":") and line[:-1] in order and number > 1:
                        self.assertEqual(lines[number - 1], "", line)
                    self.assertEqual(line, line.rstrip())
                if command is not ROOT:
                    self.assertIn("  Global switches: harmonic --help", lines)
                else:
                    self.assertEqual(lines[-1], "Run harmonic COMMAND --help for details.")

    def test_examples_layout(self):
        text = helpfmt.render(find("sam"), 80, False)
        block = text.split("\nExamples:\n", 1)[1].split("\n\n", 1)[0].splitlines()
        for command, explanation in zip(block[::2], block[1::2]):
            self.assertTrue(command.startswith("  harmonic "))
            self.assertTrue(explanation.startswith("      ") and explanation[6] != " ")

    def test_descriptions_wrap_in_their_column(self):
        for size in (60, 80, 100):
            for command in COMMANDS:
                text = helpfmt.render(command, size, False)
                for line in text.splitlines():
                    if line.startswith("  harmonic ") or line.startswith("harmonic "):
                        continue  # usage and example commands stay whole so they can be copied
                    with self.subTest(command.full_name, size=size, line=line):
                        self.assertLessEqual(len(line), size)
        switches = helpfmt.render(find("player"), 60, False).split("\nSwitches:\n")[1].split("\n\n")[0]
        rows = [line for line in switches.splitlines() if line.startswith("  -")]
        columns = {len(line) - len(line[2:].split("  ", 1)[1].lstrip()) for line in rows}
        self.assertEqual(len(columns), 1, columns)
        column = columns.pop()
        continued = [line for line in switches.splitlines() if not line.startswith(("  -", "  Global"))]
        self.assertTrue(continued)
        for line in continued:
            self.assertEqual(len(line) - len(line.lstrip()), column, line)

    def test_color_never_moves_a_column(self):
        for command in COMMANDS:
            for size in (60, 100):
                with self.subTest(command.full_name, size=size):
                    colored = helpfmt.render(command, size, True)
                    self.assertIn("\033[", colored)
                    self.assertEqual(helpfmt.plain(colored), helpfmt.render(command, size, False))
        for topic in TOPICS.values():
            self.assertEqual(helpfmt.plain(helpfmt.render_topic(topic, 80, True)), helpfmt.render_topic(topic, 80, False))

    def test_topic_pages(self):
        for topic in TOPICS.values():
            with self.subTest(topic.name):
                lines = helpfmt.render_topic(topic, 80, False).splitlines()
                self.assertEqual(lines[0], f"harmonic {topic.name} - {topic.summary}")
                headings = [line for line in lines if re.fullmatch(r"[A-Z][a-z ]+:", line)]
                self.assertEqual(headings, ["Usage:", "Description:", "Examples:"])
                for line, _ in topic.examples:
                    self.assertTrue(line.startswith("harmonic "))


class CommandTests(unittest.TestCase):
    def test_help_forms_print_the_same_text(self):
        for command in COMMANDS:
            words = list(command.path[1:])
            with self.subTest(command.full_name):
                status, expected, error = run(*words, "--help")
                self.assertEqual((status, error), (0, ""))
                self.assertEqual(expected, helpfmt.render(command, 80, False))
                self.assertEqual(run(*words, "-h")[1], expected)
                self.assertEqual(run("help", *words)[1], expected)
                if command.arguments:
                    self.assertEqual(run(*words, "missing-input", "-h")[1], expected)

    def test_help_skips_switch_values(self):
        self.assertEqual(run("catalog", "--database", "x", "import", "-h")[1], run("help", "catalog", "import")[1])

    def test_topics_and_unknown_words(self):
        status, text, _ = run("help", "residuals")
        self.assertEqual(status, 0)
        self.assertTrue(text.startswith("harmonic residuals - "))
        for words in (("help", "nonsense"), ("nonsense",), ("sam", "nonsense"), ("completion", "fish")):
            with self.subTest(words), contextlib.redirect_stderr(io.StringIO()):
                status, out, error = run(*words) if words[0] != "sam" else self.argparse_exit(*words)
                self.assertNotEqual(status, 0)
                self.assertEqual(out, "")

    def argparse_exit(self, *words):
        try:
            return run(*words)
        except SystemExit as exit:
            return exit.code, "", ""

    def test_version(self):
        from harmonic_analysis import __version__
        for words in (("--version",), ("-v",), ("sam", "prepare", "-v")):
            self.assertEqual(run(*words)[1], f"harmonic {__version__}\n")

    def test_color_and_width_from_the_environment(self):
        self.assertIn("\033[1mUsage:", run("sam", "--help", env={"NO_COLOR": "", "CLICOLOR_FORCE": "1"})[1])
        self.assertNotIn("\033[", run("sam", "--help", env={"NO_COLOR": "1", "CLICOLOR_FORCE": "1"})[1])
        narrow = run("player", "--help", env={"FZF_PREVIEW_COLUMNS": "50", "COLUMNS": "200"})[1]
        self.assertEqual(narrow, helpfmt.render(find("player"), 50, False))

    def test_help_is_fast_and_has_no_side_effects(self):
        environment = {**os.environ, "NO_COLOR": "1", "HOME": "/nonexistent-home"}
        slow = []
        for command in COMMANDS:
            words = [*command.path[1:], "--help"]
            started = time.monotonic()
            result = subprocess.run([*HARMONIC, *words], capture_output=True, text=True, env=environment,
                                    cwd=REPO / "tests", timeout=10)
            elapsed = time.monotonic() - started
            with self.subTest(command.full_name):
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertLess(elapsed, 2.0)
            if elapsed > 0.3:
                slow.append(f"{' '.join(words)} {elapsed:.2f}s")
        if slow:
            warnings.warn("help over 300 ms: " + ", ".join(slow))
        self.assertFalse((REPO / "tests/data").exists())

    def test_old_command_names_are_aliases(self):
        for module, tool in (("harmonic_analysis.sam_cli", "sam"), ("harmonic_analysis.web", "web"),
                             ("harmonic_analysis.catalog", "catalog"), ("harmonic_analysis", "analyze")):
            result = subprocess.run([sys.executable, "-m", module, "--help"], capture_output=True, text=True,
                                    env={**os.environ, "NO_COLOR": "1", "COLUMNS": "80"}, timeout=30)
            with self.subTest(module):
                self.assertEqual(result.stdout, helpfmt.render(ROOT.child(tool), 80, False))


class GeneratedFileTests(unittest.TestCase):
    def test_generated_files_are_current(self):
        result = subprocess.run([sys.executable, str(REPO / "scripts/help_files.py"), "--check"],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_completion_scripts_parse(self):
        self.assertTrue(helpfmt.zsh().startswith("#compdef harmonic\n"))
        self.assertIn("complete -F _harmonic harmonic", helpfmt.bash())
        for shell, text in (("zsh", helpfmt.zsh()), ("bash", helpfmt.bash())):
            if shutil.which(shell) is None:
                continue
            with self.subTest(shell):
                result = subprocess.run([shell, "-n"], input=text, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_zsh_groups_and_descriptions(self):
        text = helpfmt.zsh()
        for command in COMMANDS:
            for child in command.commands:
                self.assertIn(f"'{child.name}:{child.summary}'".replace("'", "'\\''")[3:-4], text)
            for switch in own_switches(command):
                self.assertIn(f"{switch.long}{'=' if switch.value else ''}[", text)
        self.assertIn("_describe -t commands", text)
        self.assertNotIn("_describe -t options", text)
        for topic in TOPICS.values():
            self.assertIn(f"{topic.name}:{topic.summary}".replace("'", "'\\''"), text)

    def test_bash_completion_offers_subcommands_switches_and_values(self):
        if shutil.which("bash") is None:
            self.skipTest("bash is not installed")
        script = helpfmt.bash() + (
            'complete_line() { COMP_WORDS=("$@"); COMP_CWORD=$(( $# - 1 )); _harmonic; printf "%s\\n" "${COMPREPLY[@]}"; }\n'
            'complete_line harmonic sam pre; echo --\n'
            'complete_line harmonic player b --view ""; echo --\n'
            'complete_line harmonic sam prepare a --se\n')
        result = subprocess.run(["bash", "--norc", "--noprofile", "-c", script], capture_output=True, text=True,
                                env={"PATH": os.environ["PATH"], "HISTFILE": ""}, timeout=10)
        first, second, third = result.stdout.split("--\n")
        self.assertEqual(set(first.split()), {"prepare", "prepare-song", "prepare-vocal-benchmark", "prepare-musdb"})
        self.assertEqual(set(second.split()), {"combined", "preset", "graphs", "controls"})
        self.assertEqual(third.split(), ["--seed"])

    def test_manpage_covers_every_command_and_topic(self):
        text = helpfmt.manpage()
        self.assertTrue(text.startswith(".TH HARMONIC 1"))
        for command in COMMANDS[1:]:
            self.assertIn(f".SS {command.full_name.replace('-', chr(92) + '-')}", text)
        for name in TOPICS:
            self.assertIn(f"\\fB{name.replace('-', chr(92) + '-')}\\fR", text)


if __name__ == "__main__":
    unittest.main()
