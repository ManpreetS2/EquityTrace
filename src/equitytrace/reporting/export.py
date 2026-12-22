"""Deterministic JSON exports for persisted research runs."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Any

from equitytrace.portfolio.models import BacktestResult
from equitytrace.reporting.html import HYPOTHETICAL_NOTICE
from equitytrace.strategy.models import fingerprint_request


class ReportingError(ValueError):
    """User-facing reporting / export failure."""


def _json_dumps(payload: dict[str, Any]) -> str:
    """Stable UTF-8 JSON with sorted keys and a trailing newline."""
    return (
        json.dumps(
            payload,
            sort_keys=True,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    )


def render_request_export(result: BacktestResult) -> str:
    """Serialize the stored BacktestRequest plus export metadata."""
    fingerprint = fingerprint_request(result.request)
    payload: dict[str, Any] = {
        "export_metadata": {
            "economic_fingerprint": fingerprint,
            "run_id": result.run_id,
            "notice": HYPOTHETICAL_NOTICE,
        },
        "request": result.request.model_dump(mode="json"),
    }
    return _json_dumps(payload)


def render_result_export(result: BacktestResult) -> str:
    """Serialize the full persisted BacktestResult plus export metadata."""
    fingerprint = fingerprint_request(result.request)
    payload: dict[str, Any] = {
        "export_metadata": {
            "economic_fingerprint": fingerprint,
            "run_id": result.run_id,
            "notice": HYPOTHETICAL_NOTICE,
        },
        "result": result.model_dump(mode="json"),
    }
    return _json_dumps(payload)


def _is_database_file(path: Path) -> bool:
    """True when *path* (following links) holds a DuckDB or SQLite database."""
    try:
        if not path.is_file():
            return False
        with path.open("rb") as handle:
            header = handle.read(16)
    except OSError as exc:
        raise ReportingError(f"Cannot check that {path} is not a database: {exc}") from exc
    return header[8:12] == b"DUCK" or header == b"SQLite format 3\x00"


def _database_owning(path: Path) -> Path | None:
    """The database a sidecar name (``x.wal``, ``x.wal.*``, ``x.tmp``) would belong to."""
    name = path.name.casefold()
    if name.endswith(".tmp"):
        return path.with_name(path.name[: -len(".tmp")])
    stem, found, rest = name.rpartition(".wal")
    if stem and found and (not rest or rest.startswith(".")):
        return path.with_name(path.name[: len(stem)])
    return None


def _refuse_database_target(target: Path, database: Path | None) -> None:
    """Refuse a path that is, or would damage, a database. ``--force`` does not override this.

    Covers the file itself, symbolic and hard links to it, its sidecar files, and directories
    that would have to be created in a sidecar's place.
    """
    protected: set[str] = set()
    bases: list[Path] = []
    if database is not None:
        # DuckDB names sidecars after the path it was given, which may itself be a link.
        bases = [Path(os.path.realpath(database.parent)) / database.name, database.resolve()]
        protected = {str(base).casefold() for base in bases}

    # Both the directory entry that gets replaced and whatever a link leads to.
    for form in (
        Path(os.path.realpath(target.parent)) / target.name,
        Path(os.path.realpath(target)),
    ):
        for candidate in (form, *form.parents):
            owner = _database_owning(candidate)
            unsafe = str(candidate).casefold() in protected or (
                owner is not None
                and (str(owner).casefold() in protected or _is_database_file(owner))
            )
            unsafe = unsafe or _is_database_file(candidate)
            unsafe = unsafe or any(
                base.exists() and candidate.exists() and candidate.samefile(base) for base in bases
            )
            if unsafe:
                raise ReportingError(
                    f"Refusing to write {target}: it is a database or one of its sidecar files. "
                    "Choose another output path."
                )


def _temporary_path(path: Path) -> Path:
    return path.with_name(f".{path.name}.tmp")


def _atomic_write_text(path: Path, content: str, *, force: bool) -> None:
    if path.exists() and not force:
        raise ReportingError(f"Output already exists at {path}. Pass --force to overwrite.")
    parent = path.parent
    if not parent.exists():
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ReportingError(f"Cannot create output directory {parent}: {exc}") from exc
    if not parent.is_dir():
        raise ReportingError(f"Output parent is not a directory: {parent}")
    tmp = _temporary_path(path)
    try:
        tmp.write_text(content, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    except OSError as exc:
        if tmp.exists():
            with contextlib.suppress(OSError):
                tmp.unlink()
        raise ReportingError(f"Failed to write {path}: {exc}") from exc


def export_run_json(
    result: BacktestResult,
    output_dir: Path,
    *,
    force: bool = False,
    database: Path | None = None,
) -> tuple[Path, Path]:
    """Write ``request.json`` and ``result.json`` under ``output_dir``."""
    request_path = output_dir / "request.json"
    result_path = output_dir / "result.json"
    for path in (request_path, result_path):
        _refuse_database_target(path, database)
        _refuse_database_target(_temporary_path(path), database)
    if output_dir.exists() and not output_dir.is_dir():
        raise ReportingError(f"Export output path is not a directory: {output_dir}")
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ReportingError(f"Cannot create export directory {output_dir}: {exc}") from exc

    for path in (request_path, result_path):
        if path.exists() and not force:
            raise ReportingError(f"Output already exists at {path}. Pass --force to overwrite.")

    _atomic_write_text(request_path, render_request_export(result), force=True)
    _atomic_write_text(result_path, render_result_export(result), force=True)
    return request_path, result_path


def write_html_report(
    path: Path, html: str, *, force: bool = False, database: Path | None = None
) -> Path:
    """Atomically write a standalone HTML report."""
    # First: "." and "/" have no file name, so no temporary name can be built from them.
    if path.is_dir():
        raise ReportingError(f"Report output path is a directory: {path}")
    _refuse_database_target(path, database)
    _refuse_database_target(_temporary_path(path), database)
    _atomic_write_text(path, html, force=force)
    return path
