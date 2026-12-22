"""`init-db` never reports success for an existing file that is not a database."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from equitytrace.cli import app
from equitytrace.database import Database

runner = CliRunner()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("some.json", b'{"a": 1}\n'),
        ("empty.json", b""),
        ("prices.csv", b"a,b\n1,2\n"),
        ("notes.txt", b"hello"),
    ],
)
def test_init_db_refuses_a_file_that_is_not_a_database(
    tmp_path: Path, name: str, content: bytes
) -> None:
    path = tmp_path / name
    path.write_bytes(content)
    result = runner.invoke(app, ["init-db", "--database", str(path)])
    assert result.exit_code == 1, result.output
    assert "not a valid DuckDB database file" in " ".join(result.output.split())
    assert "Initialized" not in result.output
    assert path.read_bytes() == content
    assert [item.name for item in tmp_path.iterdir()] == [name]


@pytest.mark.parametrize("read_only", [False, True])
def test_no_connection_opens_a_non_database(tmp_path: Path, read_only: bool) -> None:
    path = tmp_path / "some.json"
    path.write_text('{"a": 1}\n', encoding="utf-8")
    from equitytrace.database import NotADatabaseError

    with pytest.raises(NotADatabaseError):
        Database(path).connect(read_only=read_only)


@pytest.mark.parametrize("name", ["new.duckdb", "new.json"])
def test_init_db_creates_and_reopens_a_database(tmp_path: Path, name: str) -> None:
    for _ in range(2):
        result = runner.invoke(app, ["init-db", "--database", str(tmp_path / name)])
        assert result.exit_code == 0, result.output


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file locks")
def test_a_second_connection_keeps_the_lock_on_the_database(tmp_path: Path) -> None:
    path = tmp_path / "locked.duckdb"
    first = Database(path).connect()
    try:
        Database(path).connect().close()
        other = subprocess.run(
            [sys.executable, "-c", "import duckdb, sys; duckdb.connect(sys.argv[1])", str(path)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert other.returncode != 0
        assert "lock" in other.stderr.lower()
    finally:
        first.close()
