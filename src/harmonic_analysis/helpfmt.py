"""Help pages, man page and shell completions from the command-line spec (help-format v1).

Standard library only, so `harmonic --help` stays fast. Layout is computed on plain text and
colors are added per word, so colored and plain output have the same columns.
"""

from __future__ import annotations

import os
import re
import sys

from .cli_spec import GLOBAL_SWITCHES, NAME, ROOT, TOPICS, Arg, Command, Switch, Topic

BOLD, ACCENT, PLACEHOLDER, DIM, RESET = "\033[1m", "\033[36m", "\033[4m", "\033[2m", "\033[0m"
MAX_WIDTH, MAX_LEFT = 100, 26
SECTIONS = ("Usage", "Description", "Commands", "Arguments", "Switches", "Environment", "Files",
            "Examples", "See also")


def width() -> int:
    for variable in ("FZF_PREVIEW_COLUMNS", "COLUMNS"):
        value = os.environ.get(variable, "")
        if value.isdigit() and int(value) > 0:
            return max(40, min(int(value), MAX_WIDTH))
    try:
        return max(40, min(os.get_terminal_size(sys.stdout.fileno()).columns, MAX_WIDTH))
    except (OSError, ValueError):
        return 80


def color_wanted(stream=None) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("CLICOLOR_FORCE", "0") not in ("", "0") or os.environ.get("FORCE_COLOR", "0") not in ("", "0"):
        return True
    stream = stream if stream is not None else sys.stdout
    return stream.isatty() and os.environ.get("TERM") != "dumb"


# --- words and styles -------------------------------------------------------------------------

SYNTAX = re.compile(r"(?P<switch>(?<![\w-])--?[A-Za-z][\w-]*)|(?P<placeholder>(?<![\w./'-])[A-Z][A-Z0-9_]*(?:x[A-Z])?(?![\w./']))")


def syntax(text: str, color: bool, *, placeholders: bool = True, accent_words: int = 0) -> str:
    """Usage and left-column text: switches in the accent color, placeholders underlined,
    and the first accent_words words (the command name) in the accent color."""
    if not color:
        return text
    words = text.split(" ")
    head, tail = " ".join(words[:accent_words]), " ".join(words[accent_words:])

    def paint(match: re.Match) -> str:
        if match.group("switch"):
            return f"{ACCENT}{match.group(0)}{RESET}"
        return f"{PLACEHOLDER}{match.group(0)}{RESET}" if placeholders else match.group(0)

    painted = SYNTAX.sub(paint, tail)
    if not head:
        return painted
    return f"{ACCENT}{head}{RESET}" + (" " + painted if tail else "")


def wrap(words: list[tuple[str, str]], size: int) -> list[list[tuple[str, str]]]:
    lines, line, used = [], [], 0
    for word in words:
        extra = len(word[0]) + (1 if line else 0)
        if line and used + extra > size:
            lines.append(line)
            line, used = [], 0
            extra = len(word[0])
        line.append(word)
        used += extra
    if line:
        lines.append(line)
    return lines or [[]]


def paint_line(words: list[tuple[str, str]], color: bool) -> str:
    return " ".join(f"{style}{text}{RESET}" if color and style else text for text, style in words)


def words_of(text: str, style: str = "") -> list[tuple[str, str]]:
    return [(word, style) for word in text.split()]


def paragraphs(text: str, size: int, indent: int, color: bool) -> list[str]:
    out = []
    for number, paragraph in enumerate(item for item in text.split("\n\n") if item.strip()):
        if number:
            out.append("")
        out += [" " * indent + paint_line(line, color) for line in wrap(words_of(paragraph), size)]
    return out


def switch_left(switch: Switch) -> str:
    long = f"{switch.long}={switch.value}" if switch.value else switch.long
    return f"{switch.short}, {long}" if switch.short else long


def switch_words(switch: Switch) -> list[tuple[str, str]]:
    words = words_of(switch.help)
    values = ", ".join(switch.choices)
    default = switch.default_text
    if values and default:
        words += words_of(f"({values}; default: {default})", DIM)
    elif values:
        words += words_of(f"({values})", DIM)
    elif default:
        words += words_of(f"(default: {default})", DIM)
    return words


def argument_rows(argument: Arg) -> list[tuple[str, list[tuple[str, str]]]]:
    label = f"{argument.name} ..." if argument.many else argument.name
    rows = [(label, words_of(argument.help))]
    rows += [(value, words_of(TOPICS[value].summary)) for value in argument.choices]
    return rows


class Page:
    """Sections of two-column rows and paragraphs, laid out on one description column."""

    def __init__(self, size: int, color: bool):
        self.size, self.color, self.lines = size, color, []
        self.column = 0

    def set_column(self, lefts: list[str]) -> None:
        fitting = [len(left) for left in lefts if len(left) <= MAX_LEFT]
        self.column = 2 + (max(fitting) if fitting else 12) + 2

    def heading(self, title: str) -> None:
        if self.lines:
            self.lines.append("")
        self.lines.append(f"{BOLD}{title}:{RESET}" if self.color else f"{title}:")

    def row(self, left: str, words: list[tuple[str, str]], *, left_text: str = "") -> None:
        shown = left_text or syntax(left, self.color)
        room = max(20, self.size - self.column)
        wrapped = wrap(words, room)
        if len(left) + 4 > self.column:
            self.lines.append(f"  {shown}")
            first = 0
        else:
            self.lines.append(f"  {shown}{' ' * (self.column - 2 - len(left))}{paint_line(wrapped[0], self.color)}".rstrip())
            first = 1
        self.lines += [" " * self.column + paint_line(line, self.color) for line in wrapped[first:]]

    def text(self, line: str) -> None:
        self.lines.append(line)


def render(command: Command, size: int | None = None, color: bool | None = None) -> str:
    size = width() if size is None else size
    color = color_wanted() if color is None else color
    page = Page(size, color)
    rows_switches = [switch for switch in command.switches if command is ROOT or switch not in GLOBAL_SWITCHES]
    lefts = [child.name for child in command.commands]
    lefts += [label for argument in command.arguments for label, _ in argument_rows(argument)]
    lefts += [switch_left(switch) for switch in rows_switches]
    lefts += [name for name, _ in (*command.environment, *command.files)]
    page.set_column(lefts)

    name = command.full_name
    page.text(f"{ACCENT}{name}{RESET} - {command.summary}" if color else f"{name} - {command.summary}")
    page.lines.append("")
    page.lines.append(f"{BOLD}Usage:{RESET}" if color else "Usage:")
    for line in usage(command):
        page.text("  " + syntax(line, color, accent_words=len(command.path)))
    if command.description:
        page.heading("Description")
        page.lines += paragraphs(command.description, size - 2, 2, color)
    if command.commands:
        page.heading("Commands")
        for child in command.commands:
            page.row(child.name, words_of(child.summary), left_text=f"{ACCENT}{child.name}{RESET}" if color else "")
    if command.arguments:
        page.heading("Arguments")
        for argument in command.arguments:
            for left, words in argument_rows(argument):
                page.row(left, words)
    if rows_switches or command is not ROOT:
        page.heading("Switches")
        for switch in rows_switches:
            page.row(switch_left(switch), switch_words(switch))
        if command is not ROOT:
            line = f"Global switches: {NAME} --help"
            page.text("  " + (f"Global switches: {ACCENT}{NAME} --help{RESET}" if color else line))
    for title, rows in (("Environment", command.environment), ("Files", command.files)):
        if rows:
            page.heading(title)
            for left, text in rows:
                page.row(left, words_of(text), left_text=f"{ACCENT}{left}{RESET}" if color else "")
    examples(page, command.examples)
    if command.see_also:
        page.heading("See also")
        page.lines += paragraphs(", ".join(command.see_also), size - 2, 2, False)
    if command is ROOT:
        page.lines += ["", f"Run {NAME} COMMAND --help for details."]
    return "\n".join(page.lines) + "\n"


def examples(page: Page, items) -> None:
    if not items:
        return
    page.heading("Examples")
    for line, explanation in items:
        page.text("  " + syntax(line, page.color, placeholders=False, accent_words=command_words(line)))
        page.lines += paragraphs(explanation, page.size - 6, 6, False)


def command_words(line: str) -> int:
    """How many leading words of a command line name a command (harmonic sam prepare: 3)."""
    words = line.split(" ")
    if not words or words[0] != NAME:
        return 0
    command, count = ROOT, 1
    for word in words[1:]:
        command = command.child(word)
        if command is None:
            break
        count += 1
    return count


def usage(command: Command) -> tuple[str, ...]:
    if command.usage:
        return command.usage
    parts = [command.full_name]
    own = [switch for switch in command.switches if switch not in GLOBAL_SWITCHES]
    if command.commands:
        if own:
            parts.append("[switches]")
        parts.append("COMMAND [ARGUMENTS]")
        return (" ".join(parts),)
    for argument in command.arguments:
        text = f"{argument.name} ..." if argument.many else argument.name
        parts.append(f"[{text}]" if argument.optional else text)
    for switch in own:
        if switch.required:
            parts.append(f"{switch.long}={switch.value}" + (" ..." if switch.repeat else ""))
    if any(not switch.required for switch in own):
        parts.append("[switches]")
    if command.name == "help":
        return (f"{NAME} help [COMMAND ...]", f"{NAME} help TOPIC")
    return (" ".join(parts),)


def render_topic(topic: Topic, size: int | None = None, color: bool | None = None) -> str:
    size = width() if size is None else size
    color = color_wanted() if color is None else color
    page = Page(size, color)
    title = f"{NAME} {topic.name}"
    page.text(f"{ACCENT}{title}{RESET} - {topic.summary}" if color else f"{title} - {topic.summary}")
    page.lines.append("")
    page.lines.append(f"{BOLD}Usage:{RESET}" if color else "Usage:")
    for line in topic.usage:
        page.text("  " + syntax(line, color, accent_words=command_words(line)))
    page.heading("Description")
    page.lines += paragraphs(topic.description, size - 2, 2, color)
    examples(page, topic.examples)
    return "\n".join(page.lines) + "\n"


def topics_of(command: Command) -> list[str]:
    names = [value for switch in command.switches for value in (*switch.choices, *switch.suggest)]
    names += [value for argument in command.arguments for value in argument.choices]
    return list(dict.fromkeys(names))


# --- man page ---------------------------------------------------------------------------------

def roff(text: str) -> str:
    text = text.replace("\\", "\\e").replace("-", "\\-")
    return "\n".join("\\&" + line if line.startswith((".", "'")) else line for line in text.split("\n"))


def manpage() -> str:
    out = [f'.TH {NAME.upper()} 1 "" "{NAME}" "User Commands"', ".SH NAME", roff(f"{NAME} - {ROOT.summary}"),
           ".SH SYNOPSIS"]
    for line in usage(ROOT):
        out += [".nf", roff(line), ".fi"]
    out += [".SH DESCRIPTION", roff(ROOT.description), ".SH COMMANDS"]
    for command in ROOT.walk():
        if command is ROOT:
            continue
        out += [f".SS {roff(command.full_name)}", roff(command.summary) + ".", ".PP", ".nf"]
        out += [roff(line) for line in usage(command)]
        out.append(".fi")
        if command.description:
            out += [".PP", roff(command.description)]
        for argument in command.arguments:
            for left, words in argument_rows(argument):
                out += [".TP", f"\\fI{roff(left)}\\fR", roff(" ".join(word for word, _ in words))]
        for switch in command.switches:
            if switch in GLOBAL_SWITCHES:
                continue
            out += [".TP", f"\\fB{roff(switch_left(switch))}\\fR", roff(" ".join(word for word, _ in switch_words(switch)))]
        for line, explanation in command.examples:
            out += [".PP", ".nf", "  " + roff(line), ".fi", ".RS 6", roff(explanation), ".RE"]
    out += [".SH OPTIONS"]
    for switch in GLOBAL_SWITCHES:
        out += [".TP", f"\\fB{roff(switch_left(switch))}\\fR", roff(switch.help)]
    out += [".SH TOPICS", roff(f"{NAME} help TOPIC shows a page for each of these values.")]
    for topic in TOPICS.values():
        out += [".TP", f"\\fB{roff(topic.name)}\\fR", roff(topic.summary)]
    out += [".SH ENVIRONMENT"]
    for command in ROOT.walk():
        for name, text in command.environment:
            out += [".TP", f"\\fB{roff(name)}\\fR", roff(text)]
    out += [".SH EXAMPLES"]
    for line, explanation in ROOT.examples:
        out += [".PP", ".nf", "  " + roff(line), ".fi", ".RS 6", roff(explanation), ".RE"]
    return "\n".join(out) + "\n"


# --- zsh --------------------------------------------------------------------------------------

def zquote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def zbracket(text: str) -> str:
    return re.sub(r"([\\\[\]:])", r"\\\1", text)


def function_name(command: Command) -> str:
    return "_" + "_".join(part.replace("-", "_") for part in command.path)


def values_function(name: str, values) -> list[str]:
    entries = " ".join(zquote(f"{value.replace(':', chr(92) + ':')}:{TOPICS[value].summary}") for value in values)
    return [f"{name}() {{", f"  local -a values=({entries})", "  _describe -t values value values \"$@\"", "}"]


def zsh_action(kind: str, values_name: str = "") -> str:
    if values_name:
        return values_name
    return {"file": "_files", "dir": "_files -/"}.get(kind, " ")


def zsh_switch_specs(command: Command, functions: list[str]) -> list[str]:
    specs = []
    for switch in (*command.switches, *(() if command is ROOT else GLOBAL_SWITCHES)):
        names = [name for name in (switch.long, switch.short) if name]
        exclusive = "(- *)" if switch in GLOBAL_SWITCHES else (f"({' '.join(names)})" if len(names) > 1 else "")
        repeat = "*" if switch.repeat else ""
        description = f"[{zbracket(switch.help)}]"
        action = ""
        if switch.value:
            values_name = ""
            if switch.choices or switch.suggest:
                values_name = f"{function_name(command)}_{switch.dest}"
                functions += values_function(values_name, switch.choices or switch.suggest)
            action = f":{zbracket(switch.value)}:{zsh_action(switch.complete, values_name)}"
        for name in names:
            suffix = ("=" if name.startswith("--") else "+") if switch.value else ""
            specs.append(zquote(f"{repeat}{exclusive}{name}{suffix}{description}{action}"))
    return specs


def zsh_function(command: Command, functions: list[str]) -> list[str]:
    name = function_name(command)
    specs = zsh_switch_specs(command, functions)
    if not command.commands:
        for position, argument in enumerate(command.arguments, 1):
            values_name = ""
            if argument.choices:
                values_name = f"{name}_{argument.target}"
                functions += values_function(values_name, argument.choices)
            if command.name == "help":
                values_name = "_harmonic_help_words"
            lead = "*" if argument.many else (str(position) if not argument.optional else f"{position}:")
            specs.append(zquote(f"{lead}:{zbracket(argument.name)}:{zsh_action(argument.complete, values_name)}"))
            if command.name == "help":
                break
        return [f"{name}() {{", f"  _arguments -s -S \\", *[f"    {spec} \\" for spec in specs], "    && return 0",
                "  return 1", "}"]
    entries = " ".join(zquote(f"{child.name}:{child.summary}") for child in command.commands)
    lines = [f"{name}_commands() {{", f"  local -a commands=({entries})",
             f"  _describe -t commands {zquote(command.full_name + ' command')} commands \"$@\"", "}",
             f"{name}() {{", "  local curcontext=$curcontext state state_descr line ret=1", "  typeset -A opt_args",
             "  _arguments -C -s -S \\", *[f"    {spec} \\" for spec in specs],
             f"    ': :{name}_commands' \\", "    '*:: :->args' && ret=0", "  if [[ $state == args ]]; then",
             "    case $line[1] in"]
    for child in command.commands:
        lines.append(f"      {child.name}) curcontext=${{curcontext%:*:*}}:{'-'.join(child.path)}: "
                     f"{function_name(child)} && ret=0 ;;")
    lines += ["    esac", "  fi", "  return ret", "}"]
    for child in command.commands:
        lines += zsh_function(child, functions)
    return lines


def zsh() -> str:
    functions: list[str] = []
    body = zsh_function(ROOT, functions)
    topics = " ".join(zquote(f"{name}:{topic.summary}") for name, topic in TOPICS.items())
    help_words = [
        "_harmonic_help_words() {",
        "  local -a commands",
        "  local node=${(j: :)words[2,CURRENT-1]}",
        "  case \"$node\" in",
    ]
    for command in ROOT.walk():
        if command.commands:
            key = " ".join(command.path[1:])
            entries = " ".join(zquote(f"{child.name}:{child.summary}") for child in command.commands)
            help_words.append(f"    {zquote(key)}) commands=({entries}) ;;")
    help_words += [
        "    *) return 1 ;;",
        "  esac",
        "  _describe -t commands command commands",
        "  (( CURRENT == 2 )) || return",
        f"  local -a topics=({topics})",
        "  _describe -t topics topic topics",
        "}",
    ]
    header = [f"#compdef {NAME}", "# Generated by `harmonic completion zsh` from cli_spec.py; do not edit.", ""]
    return "\n".join(header + functions + help_words + body + ["", f'{function_name(ROOT)} "$@"']) + "\n"


# --- bash -------------------------------------------------------------------------------------

def bash() -> str:
    children, switches, valued, positional = [], [], [], []
    for command in ROOT.walk():
        key = " ".join(command.path)
        if command.commands:
            children.append(f"  [{bash_quote(key)}]={bash_quote(' '.join(child.name for child in command.commands))}")
        names = [name for switch in (*command.switches, *(() if command is ROOT else GLOBAL_SWITCHES))
                 for name in (switch.long, switch.short) if name]
        switches.append(f"  [{bash_quote(key)}]={bash_quote(' '.join(names))}")
        for switch in command.switches:
            if switch.value:
                kind = ("words:" + " ".join(switch.choices or switch.suggest)) if (switch.choices or switch.suggest) \
                    else (switch.complete or "none")
                for name in (switch.long, switch.short):
                    if name:
                        valued.append(f"  [{bash_quote(key + ' ' + name)}]={bash_quote(kind)}")
        kinds = []
        for argument in command.arguments:
            kinds.append(("words:" + " ".join(argument.choices)) if argument.choices else (argument.complete or "none"))
        if command.name == "help":
            kinds = ["words:" + " ".join([*(child.name for child in ROOT.commands), *TOPICS])]
        if kinds and not command.commands:
            positional.append(f"  [{bash_quote(key)}]={bash_quote(kinds[0])}")
    return "\n".join([
        "# bash completion for harmonic: generated by `harmonic completion bash` from cli_spec.py; do not edit.",
        "declare -gA _harmonic_children=(", *children, ")",
        "declare -gA _harmonic_switches=(", *switches, ")",
        "declare -gA _harmonic_valued=(", *valued, ")",
        "declare -gA _harmonic_positional=(", *positional, ")",
        "_harmonic_values() {",
        "  local kind=$1 cur=$2",
        "  case $kind in",
        "    words:*) COMPREPLY=($(compgen -W \"${kind#words:}\" -- \"$cur\")) ;;",
        "    file) compopt -o filenames 2>/dev/null; COMPREPLY=($(compgen -f -- \"$cur\")) ;;",
        "    dir) compopt -o filenames 2>/dev/null; COMPREPLY=($(compgen -d -- \"$cur\")) ;;",
        "    *) COMPREPLY=() ;;",
        "  esac",
        "}",
        "_harmonic() {",
        "  local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]} path=harmonic word i",
        "  for (( i = 1; i < COMP_CWORD; i++ )); do",
        "    word=${COMP_WORDS[i]}",
        "    if [[ -n ${_harmonic_valued[\"$path $word\"]-} && ${COMP_WORDS[i+1]-} != = ]]; then (( i++ )); continue; fi",
        "    [[ $word == = ]] && { (( i++ )); continue; }",
        "    [[ \" ${_harmonic_children[$path]-} \" == *\" $word \"* ]] && path+=\" $word\"",
        "  done",
        "  if [[ $cur == = || $prev == = ]]; then",
        "    local name=${COMP_WORDS[COMP_CWORD-1]}",
        "    [[ $cur == = ]] && cur= || name=${COMP_WORDS[COMP_CWORD-2]}",
        "    _harmonic_values \"${_harmonic_valued[\"$path $name\"]-none}\" \"$cur\"",
        "    return",
        "  fi",
        "  if [[ -n ${_harmonic_valued[\"$path $prev\"]-} ]]; then",
        "    _harmonic_values \"${_harmonic_valued[\"$path $prev\"]}\" \"$cur\"",
        "    return",
        "  fi",
        "  if [[ $cur == -* ]]; then",
        "    COMPREPLY=($(compgen -W \"${_harmonic_switches[$path]-}\" -- \"$cur\"))",
        "  elif [[ -n ${_harmonic_children[$path]-} ]]; then",
        "    COMPREPLY=($(compgen -W \"${_harmonic_children[$path]}\" -- \"$cur\"))",
        "  else",
        "    _harmonic_values \"${_harmonic_positional[$path]-file}\" \"$cur\"",
        "  fi",
        "}",
        "complete -F _harmonic harmonic",
    ]) + "\n"


def bash_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def readme_usage() -> str:
    return render(ROOT, 80, False)


def plain(text: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", text)

