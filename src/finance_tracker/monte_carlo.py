from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date

import numpy as np

from .forecast import (
    ForecastInputs,
    add_months,
    build_forecast,
    forecast_end,
    projected_stock_price,
)


class SimulationCancelled(Exception):
    pass


@dataclass(slots=True)
class MonteCarloResult:
    dates: list[date]
    p10: list[float]
    p25: list[float]
    p50: list[float]
    p75: list[float]
    p90: list[float]
    probability_below_zero: float
    probability_cash_shortfall: float
    simulations: int
    elapsed_seconds: float

    @property
    def terminal_p10(self) -> float:
        return self.p10[-1]

    @property
    def terminal_median(self) -> float:
        return self.p50[-1]

    @property
    def terminal_p90(self) -> float:
        return self.p90[-1]


def generate_stock_paths(
    inputs: ForecastInputs,
    target_dates: list[date],
    simulations: int,
    seed: int,
) -> dict[date, np.ndarray]:
    stock = inputs.stock
    unique_dates = sorted(set(target_dates))
    result: dict[date, np.ndarray] = {}
    if not unique_dates:
        return result

    historical = [value for value in unique_dates if value <= stock.price_date]
    for target in historical:
        result[target] = np.full(
            simulations, projected_stock_price(stock, target), dtype=np.float64
        )

    future = [value for value in unique_dates if value > stock.price_date]
    if not future:
        return result
    if stock.current_price <= 0:
        for target in future:
            result[target] = np.zeros(simulations, dtype=np.float64)
        return result

    rng = np.random.default_rng(seed)
    shocks = rng.standard_normal((simulations, len(future)))
    annual_growth = max(-0.999, stock.annual_appreciation / 100.0)
    continuous_drift = math.log1p(annual_growth)
    volatility = max(0.0, stock.annual_volatility / 100.0)
    previous_date = stock.price_date
    previous_prices = np.full(simulations, stock.current_price, dtype=np.float64)
    for index, target in enumerate(future):
        years = max(0.0, (target - previous_date).days / 365.25)
        exponent = (
            (continuous_drift - 0.5 * volatility * volatility) * years
            + volatility * math.sqrt(years) * shocks[:, index]
        )
        previous_prices = previous_prices * np.exp(exponent)
        result[target] = previous_prices.copy()
        previous_date = target
    return result


def run_monte_carlo(
    inputs: ForecastInputs,
    start: date,
    months: int,
    simulations: int = 2_500,
    seed: int = 42,
    progress: Callable[[int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> MonteCarloResult:
    if simulations < 1:
        raise ValueError("Simulations must be at least 1")
    started = time.perf_counter()
    end = forecast_end(start, months)
    equity_dates: list[date] = []
    for offering in inputs.espp_offerings:
        if start <= offering.purchase_date < end:
            equity_dates.extend((offering.offering_start_date, offering.purchase_date))
    equity_dates.extend(
        vest.vest_date for vest in inputs.rsu_vests if start <= vest.vest_date < end
    )
    price_paths = generate_stock_paths(inputs, equity_dates, simulations, seed)
    first_month = start.replace(day=1)
    sample_dates = [
        start,
        *(add_months(first_month, index) for index in range(1, months + 1)),
    ]
    outcomes = np.full(
        (simulations, len(sample_dates)),
        inputs.opening_balance,
        dtype=np.float64,
    )
    cash_shortfalls = np.full(simulations, inputs.opening_balance < 0, dtype=np.bool_)
    sample_ordinals = np.array([value.toordinal() for value in sample_dates])
    progress_step = max(1, simulations // 100)

    for simulation in range(simulations):
        if cancelled and cancelled():
            raise SimulationCancelled
        overrides = {
            target: values[simulation] for target, values in price_paths.items()
        }
        scenario_inputs = replace(inputs, stock_prices=overrides)
        events = build_forecast(scenario_inputs, start, months)
        if events:
            event_ordinals = np.array(
                [event.event_date.toordinal() for event in events], dtype=np.int64
            )
            cumulative = np.array(
                [event.cumulative for event in events], dtype=np.float64
            )
            positions = np.searchsorted(event_ordinals, sample_ordinals, side="left") - 1
            valid = positions >= 0
            valid[0] = False
            outcomes[simulation, valid] = cumulative[positions[valid]]
            cash_shortfalls[simulation] = bool(
                cash_shortfalls[simulation] or np.any(cumulative < 0.0)
            )
        if progress and (simulation % progress_step == 0 or simulation + 1 == simulations):
            progress(round((simulation + 1) / simulations * 100))
            time.sleep(0.001)

    percentiles = np.percentile(outcomes, (10, 25, 50, 75, 90), axis=0)
    terminal = outcomes[:, -1]
    return MonteCarloResult(
        dates=sample_dates,
        p10=percentiles[0].tolist(),
        p25=percentiles[1].tolist(),
        p50=percentiles[2].tolist(),
        p75=percentiles[3].tolist(),
        p90=percentiles[4].tolist(),
        probability_below_zero=float(np.mean(terminal < 0.0) * 100.0),
        probability_cash_shortfall=float(np.mean(cash_shortfalls) * 100.0),
        simulations=simulations,
        elapsed_seconds=time.perf_counter() - started,
    )
