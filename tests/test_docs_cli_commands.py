"""Documented ``equitytrace`` commands must resolve against the real CLI.

README.md and START_HERE.md show copy-paste ``uv run equitytrace ...`` commands.
This guard walks the Typer command tree for each one. It checks that the command
path exists and that every ``--option`` shown is accepted by that command, so a
renamed command or option fails here instead of in a new user's terminal.
It never executes a command, touches the network or reads credentials.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import typer.main

from equitytrace.cli import app

ROOT = Path(__file__).resolve().parent.parent
DOCS = ("README.md", "START_HERE.md")
COMMAND_LINE = re.compile(r"^\s*(?:uv run )?equitytrace\s+(?P<rest>\S.*)$")


def _commands_in(name: str, text: str) -> list[tuple[str, int, list[str]]]:
    """Machine-checkable commands in fenced blocks.

    A trailing backslash continues a command onto the next line, so a multi-line copy-paste
    command is checked as one command, reported at its first line.
    """
    found: list[tuple[str, int, list[str]]] = []
    lines = text.splitlines()
    in_fence = False
    index = 0
    while index < len(lines):
        line, number = lines[index], index + 1
        index += 1
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        match = COMMAND_LINE.match(line)
        if not (in_fence and match):
            continue
        rest = match.group("rest")
        while rest.rstrip().endswith("\\") and index < len(lines):
            following = lines[index].strip()
            if not following or following.startswith("```"):
                break  # a dangling backslash never continues into a blank line or the closing fence
            rest = rest.rstrip()[:-1] + " " + following
            index += 1
        rest = rest.rstrip().removesuffix("\\")
        if "<" in rest:
            continue  # placeholder example: not machine-checkable
        try:
            found.append((name, number, shlex.split(rest, comments=True)))
        except ValueError:
            continue
    return found


def _documented_commands() -> list[tuple[str, int, list[str]]]:
    found: list[tuple[str, int, list[str]]] = []
    for name in DOCS:
        found += _commands_in(name, (ROOT / name).read_text(encoding="utf-8"))
    return found


def _resolve(tokens: list[str]) -> tuple[Any, list[str]]:
    # Typer vendors its own click, so test for a command group by its ``commands`` mapping.
    command: Any = typer.main.get_command(app)
    rest = list(tokens)
    while hasattr(command, "commands") and rest and not rest[0].startswith("-"):
        sub = command.commands.get(rest[0])
        if sub is None:
            raise AssertionError(f"unknown command {rest[0]!r}")
        command, rest = sub, rest[1:]
    return command, rest


COMMANDS = _documented_commands()


def test_docs_document_cli_commands() -> None:
    assert COMMANDS, "no machine-checkable equitytrace commands found in README.md / START_HERE.md"


def _problem(doc: str, line: int, tokens: list[str]) -> str | None:
    """Why a documented command no longer matches the CLI, with file and line, or None."""
    try:
        command, rest = _resolve(tokens)
    except AssertionError as exc:
        return f"{doc}:{line}: {exc} in `equitytrace {' '.join(tokens)}`"
    known = {opt for param in command.params for opt in (*param.opts, *param.secondary_opts)}
    path = " ".join(tokens[: len(tokens) - len(rest)])
    for token in rest:
        if token.startswith("--"):
            option = token.split("=", 1)[0]
            if option not in known and option != "--help":
                return f"{doc}:{line}: option {option} is not accepted by `equitytrace {path}`"
    return None


@pytest.mark.parametrize(
    ("doc", "line", "tokens"),
    COMMANDS,
    ids=[f"{doc}:{number}" for doc, number, _ in COMMANDS],
)
def test_documented_command_and_options_exist(doc: str, line: int, tokens: list[str]) -> None:
    problem = _problem(doc, line, tokens)
    assert problem is None, problem


def test_multiline_commands_are_joined_and_their_options_checked() -> None:
    text = "```bash\nuv run equitytrace rank \\\n  --tickers AAPL \\\n  --factor roa\n```\n"
    assert _commands_in("x.md", text) == [
        ("x.md", 2, ["rank", "--tickers", "AAPL", "--factor", "roa"])
    ]


def test_multiline_documented_commands_are_covered() -> None:
    heads = {tokens[0] for doc, _, tokens in COMMANDS if doc == "START_HERE.md"}
    assert {"rank", "research", "portfolio"} <= heads
    validate = [tokens for _, _, tokens in COMMANDS if tokens[:2] == ["research", "validate"]]
    backtest = [tokens for _, _, tokens in COMMANDS if tokens[:2] == ["portfolio", "backtest"]]
    assert any("--strategy" in tokens for tokens in validate)
    assert any("--top-n" in tokens for tokens in backtest)


def test_a_renamed_option_in_a_multiline_command_fails_with_file_and_line() -> None:
    text = "```bash\nuv run equitytrace rank \\\n  --tickers AAPL \\\n  --factr roa\n```\n"
    [(doc, line, tokens)] = _commands_in("x.md", text)
    assert _problem(doc, line, tokens) == (
        "x.md:2: option --factr is not accepted by `equitytrace rank`"
    )
    renamed = _commands_in("x.md", text.replace("rank", "ranking"))
    assert "x.md:2: unknown command 'ranking'" in str(_problem(*renamed[0]))


def test_a_dangling_backslash_does_not_swallow_the_closing_fence() -> None:
    text = (
        "```bash\nuv run equitytrace rank \\\n```\n\nuv run equitytrace outside-the-fence\n\n"
        "```bash\nuv run equitytrace rank --tickers AAPL\n```\n"
    )
    assert [(line, tokens) for _, line, tokens in _commands_in("x.md", text)] == [
        (2, ["rank"]),
        (8, ["rank", "--tickers", "AAPL"]),
    ]
