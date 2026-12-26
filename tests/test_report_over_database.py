"""`research report` / `export` never write over a database or its sidecar files."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

from equitytrace.cli import app
from test_research_cli import _prepare

runner = CliRunner()


@pytest.fixture
def stored(tmp_path: Path, monkeypatch) -> tuple[Path, str]:  # type: ignore[no-untyped-def]
    db_path, strategy = _prepare(tmp_path, monkeypatch)
    result = runner.invoke(app, ["research", "run", "--strategy", str(strategy)])
    assert result.exit_code == 0, result.output
    run_id = result.output.split("run_id=")[1].split()[0]
    return db_path, run_id


def _refused(args: list[str], *databases: Path) -> None:
    before = [path.read_bytes() for path in databases]
    result = runner.invoke(app, [*args, "--force"])
    assert result.exit_code == 1, result.output
    assert "database" in result.output
    assert [path.read_bytes() for path in databases] == before


@pytest.mark.parametrize(
    "target",
    [
        "research.duckdb",
        "research.duckdb.wal",
        "research.duckdb.wal.checkpoint",
        "research.duckdb.wal/report.html",
        "research.duckdb.tmp",
        "research.duckdb.tmp/report.html",
        "RESEARCH.duckdb.WAL",
    ],
)
def test_report_refuses_database_and_sidecars(
    stored: tuple[Path, str], tmp_path: Path, target: str
) -> None:
    db_path, run_id = stored
    existed = (tmp_path / target).exists()
    _refused(["research", "report", run_id, "--output", str(tmp_path / target)], db_path)
    assert (tmp_path / target).exists() == existed
    assert not db_path.with_name(db_path.name + ".wal").exists()


@pytest.mark.parametrize("link", ["symlink_to", "hardlink_to"])
def test_report_refuses_links_to_the_database(
    stored: tuple[Path, str], tmp_path: Path, link: str
) -> None:
    db_path, run_id = stored
    target = tmp_path / "report.html"
    getattr(target, link)(db_path)
    _refused(["research", "report", run_id, "--output", str(target)], db_path)
    assert target.samefile(db_path)


def test_report_refuses_temporary_file_linked_to_the_database(
    stored: tuple[Path, str], tmp_path: Path
) -> None:
    db_path, run_id = stored
    (tmp_path / ".report.html.tmp").symlink_to(db_path)
    _refused(["research", "report", run_id, "--output", str(tmp_path / "report.html")], db_path)


def test_report_refuses_the_real_wal_of_a_linked_database(
    stored: tuple[Path, str], tmp_path: Path
) -> None:
    db_path, run_id = stored
    (tmp_path / "links").mkdir()
    alias = tmp_path / "links" / "alias.duckdb"
    alias.symlink_to(db_path)
    for target in (db_path, db_path.with_name("research.duckdb.wal"), alias):
        _refused(
            ["research", "report", run_id, "--database", str(alias), "--output", str(target)],
            db_path,
        )
    assert alias.is_symlink()


def test_report_refuses_another_database_and_its_sidecar(
    stored: tuple[Path, str], tmp_path: Path
) -> None:
    db_path, run_id = stored
    other = tmp_path / "other.db"
    other.write_bytes(db_path.read_bytes())
    lite = tmp_path / "notes.sqlite"
    conn = sqlite3.connect(lite)
    conn.execute("CREATE TABLE t (i INTEGER)")
    conn.close()
    for target in (other, lite, tmp_path / "other.db.wal"):
        _refused(["research", "report", run_id, "--output", str(target)], db_path, other, lite)
    assert not (tmp_path / "other.db.wal").exists()


@pytest.mark.parametrize("name", ["request.json", "result.json", ".result.json.tmp"])
@pytest.mark.parametrize("link", ["symlink_to", "hardlink_to"])
def test_export_refuses_links_to_the_database(
    stored: tuple[Path, str], tmp_path: Path, name: str, link: str
) -> None:
    db_path, run_id = stored
    out = tmp_path / "out"
    out.mkdir()
    getattr(out / name, link)(db_path)
    _refused(["research", "export", run_id, "--output", str(out)], db_path)
    # Nothing is written when any one target is refused.
    assert [path.name for path in out.iterdir()] == [name]


@pytest.mark.parametrize(
    "target", ["research.duckdb", "research.duckdb.wal", "research.duckdb.tmp"]
)
def test_export_refuses_database_paths_as_directory(
    stored: tuple[Path, str], tmp_path: Path, target: str
) -> None:
    db_path, run_id = stored
    existed = (tmp_path / target).exists()
    _refused(["research", "export", run_id, "--output", str(tmp_path / target)], db_path)
    assert (tmp_path / target).exists() == existed


def test_export_refuses_a_database_named_result_json(stored: tuple[Path, str]) -> None:
    db_path, run_id = stored
    named = db_path.parent / "out" / "result.json"
    named.parent.mkdir()
    named.write_bytes(db_path.read_bytes())
    _refused(
        ["research", "export", run_id, "--database", str(named), "--output", str(named.parent)],
        named,
    )


def test_force_still_overwrites_ordinary_outputs(stored: tuple[Path, str], tmp_path: Path) -> None:
    _, run_id = stored
    outputs = (("report", "report.html"), ("report", "research.duckdb.wallet.html"))
    for command, output in (*outputs, ("export", "out")):
        args = ["research", command, run_id, "--output", str(tmp_path / output)]
        for extra in ([], ["--force"]):
            result = runner.invoke(app, [*args, *extra])
            assert result.exit_code == 0, result.output


@pytest.mark.parametrize("output", [".", "/"])
def test_report_to_a_directory_without_a_name_is_an_error_message(
    stored: tuple[Path, str], output: str
) -> None:
    _, run_id = stored
    result = runner.invoke(app, ["research", "report", run_id, "--output", output, "--force"])
    assert result.exit_code == 1, (result.output, result.exception)
    assert isinstance(result.exception, SystemExit), result.exception
    assert "is a directory" in " ".join(result.output.split())


def test_report_refuses_the_wal_of_a_database_whose_name_casefolds_longer(
    stored: tuple[Path, str], tmp_path: Path
) -> None:
    db_path, run_id = stored
    named = tmp_path / "straße.duckdb"
    named.write_bytes(db_path.read_bytes())
    log = tmp_path / "straße.duckdb.wal"
    _refused(["research", "report", run_id, "--database", str(named), "--output", str(log)], named)
    assert not log.exists()
