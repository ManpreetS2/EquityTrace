"""Short command-line messages for ordinary mistakes, in place of tracebacks."""

from __future__ import annotations

import logging
from typing import Any

import duckdb
import typer
from pydantic import ValidationError
from typer.core import TyperGroup

from equitytrace.config import ConfigurationError
from equitytrace.portfolio.models import ISSUER_IDENTITY_UNAVAILABLE, BacktestRequest

logger = logging.getLogger(__name__)


class FriendlyGroup(TyperGroup):
    """Root command group: report database, file and configuration errors on one line."""

    def invoke(self, ctx: Any) -> Any:
        try:
            return super().invoke(ctx)
        except BrokenPipeError:
            raise
        except (duckdb.IOException, duckdb.PermissionException, OSError, ConfigurationError) as exc:
            logger.debug("Command failed", exc_info=True)
            typer.echo(f"Error: {' '.join(str(exc).split())}", err=True)
            raise typer.Exit(1) from exc


def validation_message(exc: ValidationError) -> str:
    """One line naming the command option behind each rejected value."""
    parts: list[str] = []
    for error in exc.errors():
        message = str(error.get("msg", "invalid")).removeprefix("Value error, ")
        loc = error.get("loc", ())
        option = f"--{str(loc[0]).replace('_', '-')}: " if loc else ""
        parts.append(option + message)
    return "; ".join(parts)


def comma_hint(tickers: list[str]) -> str | None:
    """A message when tickers were separated by spaces instead of commas."""
    if not any(len(item.split()) > 1 for item in tickers):
        return None
    example = ",".join(symbol for item in tickers for symbol in item.split())
    return f"Separate tickers with commas: --tickers {example}"


def reason_hint(reason: str | None, request: BacktestRequest) -> str | None:
    """What to do about a reason code that usually means data has not been ingested."""
    if reason == ISSUER_IDENTITY_UNAVAILABLE:
        return (
            "A ticker has no stored issuer. Run `equitytrace ingest TICKER` for each of: "
            f"{', '.join(request.tickers)}."
        )
    if reason == "calendar_missing":
        symbol = request.calendar_symbol
        return (
            f"No stored {symbol} price session covers a requested date. Run "
            f"`equitytrace market ingest {symbol} --start YYYY-MM-DD --end YYYY-MM-DD`, "
            "and use stored trading days for explicit dates."
        )
    return None
