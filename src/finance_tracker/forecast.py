from __future__ import annotations

import calendar
from dataclasses import dataclass, field, replace
from datetime import date

from .models import (
    EsppOffering,
    ForecastEvent,
    MonthlyIncome,
    OneOffExpense,
    Person,
    RecurringExpense,
    RsuVest,
    StockAssumption,
)


def add_months(value: date, months: int) -> date:
    index = value.year * 12 + value.month - 1 + months
    year, zero_month = divmod(index, 12)
    month = zero_month + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def forecast_end(start: date, months: int) -> date:
    return add_months(start.replace(day=1), months)


def pay_date(month: date, preferred_day: int) -> date:
    last_day = calendar.monthrange(month.year, month.month)[1]
    return date(month.year, month.month, min(preferred_day, last_day))


def offering_start_for_purchase(purchase_date: date) -> date:
    if purchase_date.month == 1:
        return date(purchase_date.year - 1, 8, 1)
    if purchase_date.month == 7:
        return date(purchase_date.year, 2, 1)
    return add_months(purchase_date, -6)


def tax_year_key(value: date) -> int:
    return value.year if value >= date(value.year, 4, 6) else value.year - 1


def projected_stock_price(stock: StockAssumption, target_date: date) -> float:
    if stock.current_price <= 0:
        return 0.0
    annual_rate = max(-99.9, stock.annual_appreciation) / 100.0
    years = (target_date - stock.price_date).days / 365.25
    return stock.current_price * (1.0 + annual_rate) ** years


def plan_for_month(plans: list[MonthlyIncome], month: date) -> MonthlyIncome | None:
    if not plans:
        return None
    target = month.replace(day=1)
    prior = [plan for plan in plans if plan.month.replace(day=1) <= target]
    if not prior:
        return None
    plan = prior[-1]
    if plan.month.replace(day=1) != target and plan.additional_pay:
        return replace(plan, additional_pay=0.0)
    return plan


@dataclass(slots=True)
class ForecastInputs:
    monthly_incomes: list[MonthlyIncome]
    espp_offerings: list[EsppOffering]
    rsu_vests: list[RsuVest]
    recurring_expenses: list[RecurringExpense]
    one_off_expenses: list[OneOffExpense]
    people: list[Person]
    stock: StockAssumption
    opening_espp_pots: dict[int, float] = field(default_factory=dict)
    stock_prices: dict[date, float] = field(default_factory=dict)
    opening_balance: float = 0.0


@dataclass(slots=True)
class MonthlyForecastRow:
    period_start: date
    income: float
    equity: float
    spending: float
    net_change: float
    closing_balance: float


def stock_price_for(inputs: ForecastInputs, target_date: date) -> float:
    return inputs.stock_prices.get(
        target_date, projected_stock_price(inputs.stock, target_date)
    )


def monthly_forecast_rows(
    events: list[ForecastEvent],
    start: date,
    months: int,
    opening_balance: float,
) -> list[MonthlyForecastRow]:
    rows: list[MonthlyForecastRow] = []
    closing_balance = opening_balance
    first_month = start.replace(day=1)
    for index in range(months):
        period_start = add_months(first_month, index)
        period_end = add_months(first_month, index + 1)
        event_start = max(start, period_start)
        period_events = [
            event
            for event in events
            if event_start <= event.event_date < period_end
        ]
        income = sum(
            event.amount for event in period_events if event.category == "Income"
        )
        equity = sum(
            event.amount for event in period_events if event.category == "Equity"
        )
        spending = -sum(
            event.amount
            for event in period_events
            if event.amount < 0 and event.category not in {"Income", "Equity"}
        )
        net_change = sum(event.amount for event in period_events)
        closing_balance += net_change
        rows.append(
            MonthlyForecastRow(
                period_start,
                income,
                equity,
                spending,
                net_change,
                closing_balance,
            )
        )
    return rows


def lowest_cash_point(
    events: list[ForecastEvent], opening_balance: float
) -> tuple[float, date | None]:
    lowest = opening_balance
    lowest_date: date | None = None
    for event in events:
        if event.cumulative < lowest:
            lowest = event.cumulative
            lowest_date = event.event_date
    return lowest, lowest_date


def first_negative_date(events: list[ForecastEvent]) -> date | None:
    return next(
        (event.event_date for event in events if event.cumulative < 0),
        None,
    )


def build_forecast(
    inputs: ForecastInputs,
    start: date,
    months: int = 12,
) -> list[ForecastEvent]:
    from .forecast_builder import ForecastBuilder

    return ForecastBuilder(inputs, start, months).build()
