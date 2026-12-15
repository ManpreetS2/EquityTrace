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


def _documented_commands() -> list[tuple[str, int, list[str]]]:
    found: list[tuple[str, int, list[str]]] = []
    for name in DOCS:
        in_fence = False
        for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            match = COMMAND_LINE.match(line)
            if not (in_fence and match):
                continue
            rest = match.group("rest").split("#", 1)[0]
            if "\\" in rest or "<" in rest:
                continue  # multi-line or placeholder example: not machine-checkable
            try:
                found.append((name, number, shlex.split(rest)))
            except ValueError:
                continue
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


@pytest.mark.parametrize(
    ("doc", "line", "tokens"),
    COMMANDS,
    ids=[f"{doc}:{number}" for doc, number, _ in COMMANDS],
)
def test_documented_command_and_options_exist(doc: str, line: int, tokens: list[str]) -> None:
    try:
        command, rest = _resolve(tokens)
    except AssertionError as exc:
        pytest.fail(f"{doc}:{line}: {exc} in `equitytrace {' '.join(tokens)}`")
    known = {opt for param in command.params for opt in (*param.opts, *param.secondary_opts)}
    for token in rest:
        if token.startswith("--"):
            option = token.split("=", 1)[0]
            path = " ".join(tokens[: len(tokens) - len(rest)])
            assert option in known or option == "--help", (
                f"{doc}:{line}: option {option} is not accepted by `equitytrace {path}`"
            )
