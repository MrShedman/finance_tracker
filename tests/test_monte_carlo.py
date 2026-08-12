from datetime import date

import numpy as np
import pytest

from finance_tracker.forecast import ForecastInputs, build_forecast, projected_stock_price
from finance_tracker.models import (
    MonthlyIncome,
    OneOffExpense,
    Person,
    RsuVest,
    StockAssumption,
)
from finance_tracker.monte_carlo import generate_stock_paths, run_monte_carlo
from finance_tracker.tax import REST_OF_UK


PERSON = Person(1, "Me", REST_OF_UK, 28, True)


def stock_only_inputs(stock: StockAssumption) -> ForecastInputs:
    return ForecastInputs(
        monthly_incomes=[],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[],
        people=[PERSON],
        stock=stock,
    )


def test_zero_volatility_paths_match_compound_projection():
    stock = StockAssumption("ACME", 100, date(2026, 1, 1), 10, 0)
    inputs = stock_only_inputs(stock)
    target = date(2027, 1, 1)

    paths = generate_stock_paths(inputs, [target], simulations=50, seed=42)

    assert paths[target] == pytest.approx(
        np.full(50, projected_stock_price(stock, target))
    )


def test_seeded_stock_paths_are_reproducible_and_vary_by_scenario():
    stock = StockAssumption("ACME", 100, date(2026, 1, 1), 8, 30)
    inputs = stock_only_inputs(stock)
    dates = [date(2026, 7, 1), date(2027, 1, 1)]

    first = generate_stock_paths(inputs, dates, simulations=100, seed=123)
    second = generate_stock_paths(inputs, dates, simulations=100, seed=123)

    assert np.array_equal(first[dates[1]], second[dates[1]])
    assert np.std(first[dates[1]]) > np.std(first[dates[0]])
    assert np.all(first[dates[0]] > 0)
    assert np.all(first[dates[1]] > 0)


def test_zero_volatility_monte_carlo_matches_deterministic_forecast():
    stock = StockAssumption("ACME", 100, date(2026, 1, 1), 10, 0)
    inputs = ForecastInputs(
        monthly_incomes=[
            MonthlyIncome(None, date(2026, 1, 1), 48_000, person_id=1)
        ],
        espp_offerings=[],
        rsu_vests=[RsuVest(None, 1, date(2026, 2, 15), 20)],
        recurring_expenses=[],
        one_off_expenses=[],
        people=[PERSON],
        stock=stock,
    )

    result = run_monte_carlo(
        inputs, date(2026, 1, 1), months=3, simulations=25, seed=7
    )
    deterministic = build_forecast(inputs, date(2026, 1, 1), months=3)

    assert result.terminal_p10 == pytest.approx(deterministic[-1].cumulative)
    assert result.terminal_median == pytest.approx(deterministic[-1].cumulative)
    assert result.terminal_p90 == pytest.approx(deterministic[-1].cumulative)
    assert result.probability_below_zero == 0


def test_simulation_count_must_be_positive():
    with pytest.raises(ValueError, match="at least 1"):
        run_monte_carlo(
            stock_only_inputs(
                StockAssumption("ACME", 100, date(2026, 1, 1), 0, 30)
            ),
            date(2026, 1, 1),
            months=12,
            simulations=0,
        )


def test_simulation_reports_cash_shortfall_from_opening_balance():
    inputs = stock_only_inputs(
        StockAssumption("ACME", 100, date(2026, 1, 1), 0, 30)
    )
    inputs.opening_balance = 100
    inputs.one_off_expenses = [
        OneOffExpense(None, "Repair", "Home", 200, date(2026, 1, 15))
    ]
    result = run_monte_carlo(
        inputs, date(2026, 1, 1), months=1, simulations=10
    )
    assert result.p50[0] == 100
    assert result.terminal_median == -100
    assert result.probability_cash_shortfall == 100


def test_monte_carlo_samples_calendar_month_boundaries():
    inputs = stock_only_inputs(
        StockAssumption("ACME", 100, date(2026, 1, 1), 0, 0)
    )
    inputs.opening_balance = 1_000
    inputs.one_off_expenses = [
        OneOffExpense(None, "Month end", "Other", 100, date(2026, 8, 31)),
        OneOffExpense(None, "Next month", "Other", 200, date(2026, 9, 1)),
    ]
    result = run_monte_carlo(
        inputs, date(2026, 8, 12), months=2, simulations=5
    )
    assert result.dates == [
        date(2026, 8, 12),
        date(2026, 9, 1),
        date(2026, 10, 1),
    ]
    assert result.p50 == [1_000, 900, 700]
