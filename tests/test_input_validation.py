"""Placeholder or malformed SEC emails and non-positive market caps are rejected."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from equitytrace.cli import app
from equitytrace.config import ConfigurationError, Settings

runner = CliRunner()


def _settings(email: str) -> Settings:
    return Settings(_env_file=None, EQUITYTRACE_SEC_EMAIL=email)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "email",
    [
        "you@example.com",
        "YOU@Example.COM",
        "your.email@example.org",
        "your_email@example.net",
        "you@yourdomain.com",
        "not-an-email",
        "me@",
        "@company.com",
        "me@localhost",
        "me@company..com",
        "me@@company.com",
        "me @company.com",
        "Me <me@company.com>",
        "mé@company.com",
    ],
)
def test_placeholder_or_malformed_sec_email_is_rejected(email: str) -> None:
    with pytest.raises(ConfigurationError, match="EQUITYTRACE_SEC_EMAIL"):
        _settings(email).user_agent()


@pytest.mark.parametrize(
    "email",
    [
        "ci@example.com",
        "tests@example.com",
        "fixture@example.invalid",
        "capacity-qualification@example.invalid",
        "first.last+edgar@sub.company.co.uk",
        "o'neil@my-firm.io",
    ],
)
def test_ordinary_sec_email_is_accepted(email: str) -> None:
    assert email in _settings(email).user_agent()


def test_resolve_reports_placeholder_email(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no_requests(*_args: object) -> None:
        raise AssertionError("the email must be rejected before any SEC request")

    monkeypatch.setattr("equitytrace.cli.resolve_ticker", _no_requests)
    monkeypatch.setenv("EQUITYTRACE_SEC_EMAIL", "you@example.com")
    result = runner.invoke(app, ["resolve", "AAPL"])
    assert result.exit_code == 1, result.output
    assert "EQUITYTRACE_SEC_EMAIL" in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize("command", [["factor", "AAA", "earnings-yield"], ["factors", "AAA"]])
@pytest.mark.parametrize("value", ["-5", "0", "nan", "inf"])
def test_market_cap_must_be_a_positive_number(
    tmp_path: Path, command: list[str], value: str
) -> None:
    path = tmp_path / "t.duckdb"
    assert runner.invoke(app, ["init-db", "--database", str(path)]).exit_code == 0
    args = [*command, "--period", "FY2023", "--market-cap", value, "--database", str(path)]
    result = runner.invoke(app, args)
    assert result.exit_code == 2, result.output
    assert "positive number" in " ".join(result.output.replace("│", " ").split())


@pytest.mark.parametrize(
    "email",
    [
        "your-email@example.com",
        "your@email.com",
        "youremail@domain.com",
        "name@yourcompany.com",
    ],
)
def test_common_placeholders_are_rejected(email: str) -> None:
    with pytest.raises(ConfigurationError):
        Settings(EQUITYTRACE_SEC_EMAIL=email, _env_file=None).require_sec_identity()


@pytest.mark.parametrize("email", ["user@example.xn--p1ai", "jo@yourstory.com", "name@acme.io"])
def test_real_looking_addresses_are_kept(email: str) -> None:
    Settings(EQUITYTRACE_SEC_EMAIL=email, _env_file=None).require_sec_identity()
