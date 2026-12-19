"""Monthly/quarterly schedules through the engine, calendar edge cases, baseline guards."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pytest

from equitytrace.database import Database
from equitytrace.portfolio.baselines import BaselineUnavailable, inverse_volatility
from equitytrace.portfolio.calendar import (
    CalendarError,
    CalendarSession,
    next_session,
    resolve_decision_sessions,
    resolve_rebalance_pairs,
    sessions_from_bars,
)
from equitytrace.portfolio.models import (
    BacktestRequest,
    BacktestResult,
    PortfolioBaseline,
    PortfolioRunStatus,
    PortfolioSchedule,
)
from equitytrace.portfolio.returns import ReturnMatrix
from helpers.portfolio_fixtures import (
    add_adjusted_bars,
    annual_roa_facts,
    run_backtest,
    seed_issuer,
    weekdays,
)

KNOWN = datetime(2023, 6, 1, tzinfo=UTC)
FIRST_DAY = date(2024, 1, 1)
DAYS = weekdays(FIRST_DAY, 300)  # 2024-01-01 .. 2025-02-xx, weekday-only calendar


def _calendar(days: list[date]) -> list[CalendarSession]:
    return [
        CalendarSession(
            trading_date=day,
            available_at=datetime(day.year, day.month, day.day, 21, 15, tzinfo=UTC),
            instrument_id="cal",
        )
        for day in days
    ]


def _last_per_month(days: list[date], *, months: set[int] | None = None) -> list[date]:
    last: dict[tuple[int, int], date] = {}
    for day in days:
        if months is None or day.month in months:
            last[(day.year, day.month)] = day
    return [last[key] for key in sorted(last)]


def _seed(db: Database) -> None:
    with db.session() as conn:
        for ticker, cik, income in (("AAA", "0001000001", 20.0), ("BBB", "0001000002", 10.0)):
            seed_issuer(
                conn,
                ticker=ticker,
                cik=cik,
                facts=annual_roa_facts(
                    cik=cik,
                    fiscal_year=2023,
                    net_income=income,
                    assets=100.0,
                    prior_assets=100.0,
                    available_at=KNOWN,
                    accession=f"{ticker.lower()}-2023",
                ),
            )
        for ticker in ("SPY", "AAA", "BBB"):
            add_adjusted_bars(conn, ticker, [(day, 100.0) for day in DAYS])


def _request(schedule: PortfolioSchedule, *, start: date, end: date) -> BacktestRequest:
    return BacktestRequest(
        tickers=("AAA", "BBB"),
        factor="roa",
        top_n=2,
        baseline=PortfolioBaseline.EQUAL_WEIGHT,
        start_date=start,
        end_date=end,
        schedule=schedule,
        cost_bps=10.0,
        benchmark_symbol="SPY",
    )


def _decision_effective(result: BacktestResult) -> list[tuple[date, date]]:
    return [(row.decision_at.date(), row.target_effective_at.date()) for row in result.rebalances]


def _expected_pairs(decisions: list[date]) -> list[tuple[date, date]]:
    return [(day, DAYS[DAYS.index(day) + 1]) for day in decisions]


def test_monthly_schedule_runs_through_engine(db: Database) -> None:
    _seed(db)
    end = date(2024, 6, 28)
    result = run_backtest(db, _request(PortfolioSchedule.MONTHLY, start=FIRST_DAY, end=end))
    assert result.status is PortfolioRunStatus.SUCCESS
    in_window = [day for day in DAYS if day <= end]
    decisions = _last_per_month(in_window)
    assert [d.month for d in decisions] == [1, 2, 3, 4, 5, 6]
    # Jan 31, Feb 29, Mar 29 (Good Friday is not a weekday holiday here), ...
    assert decisions[0] == date(2024, 1, 31)
    assert decisions[1] == date(2024, 2, 29)
    # June 28 is the last in-window session but its next session (July 1) is after
    # end_date: that decision is dropped, not executed.
    expected = _expected_pairs(decisions[:-1])
    assert _decision_effective(result) == expected
    for decision, effective in _decision_effective(result):
        assert effective > decision
        assert effective == next(day for day in DAYS if day > decision)


def test_quarterly_schedule_runs_through_engine(db: Database) -> None:
    _seed(db)
    end = date(2024, 12, 20)
    result = run_backtest(db, _request(PortfolioSchedule.QUARTERLY, start=FIRST_DAY, end=end))
    assert result.status is PortfolioRunStatus.SUCCESS
    in_window = [day for day in DAYS if day <= end]
    decisions = _last_per_month(in_window, months={3, 6, 9, 12})
    # December is in window but cut off mid-month at the 20th: still the last stored
    # in-window December session, so it is a decision if its next session fits.
    assert [d.month for d in decisions] == [3, 6, 9, 12]
    assert decisions[:3] == [date(2024, 3, 29), date(2024, 6, 28), date(2024, 9, 30)]
    assert decisions[3] == date(2024, 12, 20)
    # Dec 20's next session (Dec 23) is after end_date -> dropped.
    assert _decision_effective(result) == _expected_pairs(decisions[:3])
    assert {decision.month for decision, _ in _decision_effective(result)} == {3, 6, 9}


def test_decision_whose_next_session_is_after_end_is_dropped_not_executed() -> None:
    sessions = _calendar(DAYS)
    end = date(2024, 3, 29)  # last session of March; April 1 is after end
    pairs = resolve_rebalance_pairs(
        sessions,
        schedule=PortfolioSchedule.MONTHLY,
        start_date=FIRST_DAY,
        end_date=end,
    )
    assert [decision.trading_date for decision, _ in pairs] == [
        date(2024, 1, 31),
        date(2024, 2, 29),
    ]
    assert all(effective.trading_date <= end for _, effective in pairs)
    # The un-capped decision list still contains March; only pairing drops it.
    decisions = resolve_decision_sessions(
        sessions,
        schedule=PortfolioSchedule.MONTHLY,
        start_date=FIRST_DAY,
        end_date=end,
    )
    assert decisions[-1].trading_date == end


def test_dropped_final_decision_does_not_execute_in_engine(db: Database) -> None:
    _seed(db)
    end = date(2024, 3, 29)
    result = run_backtest(db, _request(PortfolioSchedule.MONTHLY, start=FIRST_DAY, end=end))
    assert result.status is PortfolioRunStatus.SUCCESS
    decision_dates = [decision for decision, _ in _decision_effective(result)]
    assert end not in decision_dates
    assert decision_dates == [date(2024, 1, 31), date(2024, 2, 29)]
    assert all(effective <= end for _, effective in _decision_effective(result))


def test_mid_month_end_date_uses_last_in_window_session_of_that_month(db: Database) -> None:
    """docs/metrics.md: last stored *in-window* session of each represented month."""
    _seed(db)
    end = date(2024, 4, 17)  # Wednesday mid-April; Apr 18 exists and is after-window
    sessions = _calendar(DAYS)
    decisions = resolve_decision_sessions(
        sessions,
        schedule=PortfolioSchedule.MONTHLY,
        start_date=FIRST_DAY,
        end_date=end,
    )
    assert decisions[-1].trading_date == end  # April is represented by its last in-window day
    assert decisions[-1].trading_date != date(2024, 4, 30)
    result = run_backtest(db, _request(PortfolioSchedule.MONTHLY, start=FIRST_DAY, end=end))
    assert result.status is PortfolioRunStatus.SUCCESS
    pairs = _decision_effective(result)
    # April decision (Apr 17) targets Apr 18 which is after end_date: not executable.
    assert [decision.month for decision, _ in pairs] == [1, 2, 3]
    assert all(effective <= end for _, effective in pairs)


def test_mid_month_end_always_drops_that_months_partial_decision() -> None:
    """The last in-window session is end_date itself, so its next session is out of window."""
    sessions = _calendar(DAYS)
    end = date(2024, 4, 18)
    pairs = resolve_rebalance_pairs(
        sessions,
        schedule=PortfolioSchedule.MONTHLY,
        start_date=FIRST_DAY,
        end_date=end,
    )
    assert pairs[-1][0].trading_date == date(2024, 3, 29)
    assert pairs[-1][1].trading_date == date(2024, 4, 1)


def test_monthly_start_date_mid_month_ignores_earlier_sessions() -> None:
    sessions = _calendar(DAYS)
    decisions = resolve_decision_sessions(
        sessions,
        schedule=PortfolioSchedule.MONTHLY,
        start_date=date(2024, 2, 10),
        end_date=date(2024, 4, 30),
    )
    assert [d.trading_date for d in decisions] == [
        date(2024, 2, 29),
        date(2024, 3, 29),
        date(2024, 4, 30),
    ]


def test_quarterly_ignores_non_quarter_months() -> None:
    sessions = _calendar(DAYS)
    decisions = resolve_decision_sessions(
        sessions,
        schedule=PortfolioSchedule.QUARTERLY,
        start_date=date(2024, 4, 1),
        end_date=date(2024, 8, 30),
    )
    assert [d.trading_date for d in decisions] == [date(2024, 6, 28)]


def test_no_executable_pairs_is_calendar_missing() -> None:
    sessions = _calendar([date(2024, 1, 2), date(2024, 1, 3)])
    with pytest.raises(CalendarError) as err:
        resolve_rebalance_pairs(
            sessions,
            schedule=PortfolioSchedule.MONTHLY,
            start_date=date(2024, 1, 2),
            end_date=date(2024, 1, 3),
        )
    assert err.value.reason == "calendar_missing"


def test_empty_calendar_is_calendar_missing() -> None:
    for schedule in PortfolioSchedule:
        with pytest.raises(CalendarError) as err:
            resolve_decision_sessions(
                [],
                schedule=schedule,
                start_date=date(2024, 1, 2),
                end_date=date(2024, 1, 3),
            )
        assert err.value.reason == "calendar_missing"


def test_explicit_pairs_dedupe_sort_and_report_effective() -> None:
    sessions = _calendar(DAYS)
    pairs = resolve_rebalance_pairs(
        sessions,
        schedule=PortfolioSchedule.EXPLICIT,
        start_date=FIRST_DAY,
        end_date=date(2024, 3, 1),
        explicit_dates=(date(2024, 2, 1), date(2024, 1, 15), date(2024, 2, 1)),
    )
    assert [(d.trading_date, e.trading_date) for d, e in pairs] == [
        (date(2024, 1, 15), date(2024, 1, 16)),
        (date(2024, 2, 1), date(2024, 2, 2)),
    ]
    decisions = resolve_decision_sessions(
        sessions,
        schedule=PortfolioSchedule.EXPLICIT,
        start_date=FIRST_DAY,
        end_date=date(2024, 3, 1),
        explicit_dates=(date(2024, 2, 1), date(2024, 1, 15)),
    )
    assert [d.trading_date for d in decisions] == [date(2024, 1, 15), date(2024, 2, 1)]


def test_explicit_date_not_a_stored_session_fails_closed() -> None:
    sessions = _calendar(DAYS)
    with pytest.raises(CalendarError) as err:
        resolve_rebalance_pairs(
            sessions,
            schedule=PortfolioSchedule.EXPLICIT,
            start_date=FIRST_DAY,
            end_date=date(2024, 3, 1),
            explicit_dates=(date(2024, 1, 6),),  # Saturday
        )
    assert err.value.reason == "calendar_missing"


def test_explicit_with_no_dates_is_calendar_missing() -> None:
    with pytest.raises(CalendarError) as err:
        resolve_rebalance_pairs(
            _calendar(DAYS),
            schedule=PortfolioSchedule.EXPLICIT,
            start_date=FIRST_DAY,
            end_date=date(2024, 3, 1),
        )
    assert err.value.reason == "calendar_missing"


def test_next_session_none_at_end_of_calendar() -> None:
    sessions = _calendar(DAYS[:3])
    assert next_session(sessions, sessions[0]) is sessions[1]
    assert next_session(sessions, sessions[-1]) is None


def test_sessions_from_bars_rejects_duplicate_dates_and_sorts() -> None:
    from decimal import Decimal

    from equitytrace.market.models import (
        DailyPriceBar,
        MarketDataProviderName,
        PriceAdjustmentMode,
    )

    def bar(day: date) -> DailyPriceBar:
        price = Decimal("1")
        return DailyPriceBar(
            instrument_id="cal",
            provider=MarketDataProviderName.TWELVE_DATA,
            trading_date=day,
            adjustment_mode=PriceAdjustmentMode.ALL,
            open=price,
            high=price,
            low=price,
            close=price,
            volume=1,
            available_at=datetime(day.year, day.month, day.day, 21, 15, tzinfo=UTC),
            fetched_at=datetime(2025, 1, 2, tzinfo=UTC),
        )

    ordered = sessions_from_bars([bar(date(2024, 1, 3)), bar(date(2024, 1, 2))])
    assert [s.trading_date for s in ordered] == [date(2024, 1, 2), date(2024, 1, 3)]
    with pytest.raises(CalendarError) as err:
        sessions_from_bars([bar(date(2024, 1, 2)), bar(date(2024, 1, 2))])
    assert err.value.reason == "calendar_missing"


def _matrix(returns: dict[str, tuple[float, ...]]) -> ReturnMatrix:
    return ReturnMatrix(symbols=tuple(returns), dates=(), returns=returns)


def test_inverse_vol_zero_variance_is_unavailable() -> None:
    with pytest.raises(BaselineUnavailable):
        inverse_volatility(_matrix({"AAA": (0.01, 0.01, 0.01), "BBB": (0.01, -0.01, 0.02)}))


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="stdev raises AttributeError on nan/inf returns, not BaselineUnavailable",
)
@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_inverse_vol_non_finite_returns_are_unavailable(bad: float) -> None:
    with pytest.raises(BaselineUnavailable):
        inverse_volatility(_matrix({"AAA": (0.01, bad, 0.02), "BBB": (0.01, -0.01, 0.02)}))


@pytest.mark.xfail(
    strict=True,
    raises=OverflowError,
    reason="sigma overflowing float escapes as OverflowError instead of BaselineUnavailable",
)
def test_inverse_vol_overflowing_sigma_is_unavailable() -> None:
    with pytest.raises(BaselineUnavailable):
        inverse_volatility(_matrix({"AAA": (1.7e308, -1.7e308), "BBB": (0.01, -0.01)}))


def test_inverse_vol_non_finite_inverse_is_unavailable() -> None:
    # sigma is the smallest denormal, so 1 / sigma overflows to inf.
    with pytest.raises(BaselineUnavailable):
        inverse_volatility(_matrix({"AAA": (0.0, 5e-324), "BBB": (0.01, -0.01)}))


def test_inverse_vol_weights_sum_to_one() -> None:
    weights = inverse_volatility(_matrix({"AAA": (0.01, -0.01, 0.02), "BBB": (0.02, -0.02, 0.04)}))
    assert sum(weights.values()) == pytest.approx(1.0)
    assert weights["AAA"] == pytest.approx(2.0 * weights["BBB"])
