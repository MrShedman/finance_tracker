from datetime import date

import pytest

from finance_tracker.forecast import (
    ForecastInputs,
    build_forecast,
    first_negative_date,
    monthly_forecast_rows,
    plan_for_month,
    projected_stock_price,
)
from finance_tracker.models import (
    EsppOffering,
    MonthlyIncome,
    OneOffExpense,
    Person,
    RecurringExpense,
    StockAssumption,
)
from finance_tracker.tax import REST_OF_UK


PERSON = Person(1, "Me", REST_OF_UK, 28, True)
PARTNER = Person(2, "Partner", REST_OF_UK, 28, False)
STOCK = StockAssumption("ACME", 100, date(2026, 1, 1), 0)


def test_monthly_plan_carries_forward():
    january = MonthlyIncome(None, date(2026, 1, 1), 48_000, additional_pay=5_000)
    july = MonthlyIncome(None, date(2026, 7, 1), 60_000)
    plans = [january, july]
    assert plan_for_month(plans, date(2025, 12, 1)) is None
    may = plan_for_month(plans, date(2026, 5, 1))
    assert may.annual_salary == january.annual_salary
    assert may.additional_pay == 0
    assert plan_for_month(plans, date(2026, 10, 1)) is july


def test_forecast_combines_pay_espp_and_expenses():
    plan = MonthlyIncome(
        None,
        date(2026, 1, 1),
        annual_salary=12_000,
        espp_percent=10,
        person_id=1,
    )
    inputs = ForecastInputs(
        monthly_incomes=[plan],
        espp_offerings=[
            EsppOffering(None, 1, date(2025, 8, 1), date(2026, 1, 31))
        ],
        rsu_vests=[],
        recurring_expenses=[
            RecurringExpense(None, "Bill", "Bills", 100, 1, date(2026, 1, 15))
        ],
        one_off_expenses=[
            OneOffExpense(None, "Trip", "Holiday", 50, date(2026, 2, 10))
        ],
        people=[PERSON, PARTNER],
        stock=STOCK,
    )
    events = build_forecast(inputs, date(2026, 1, 1), 2)
    assert [event.label for event in events].count("Me payslip") == 2
    purchase = next(event for event in events if event.label == "Me ESPP shares purchased")
    assert purchase.amount == pytest.approx(100 / 0.85)
    assert events[-1].cumulative == pytest.approx(1_800 + 100 / 0.85 - 250)


def test_opening_espp_pot_only_adds_gain_to_zero_based_forecast():
    inputs = ForecastInputs(
        monthly_incomes=[],
        espp_offerings=[
            EsppOffering(None, 1, date(2025, 8, 1), date(2026, 1, 31))
        ],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[],
        people=[PERSON, PARTNER],
        stock=STOCK,
        opening_espp_pots={1: 850},
    )
    events = build_forecast(inputs, date(2026, 1, 1), 1)
    assert events[0].amount == pytest.approx(150)


def test_invalid_zero_month_recurrence_cannot_stall_forecast():
    inputs = ForecastInputs(
        monthly_incomes=[],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[
            RecurringExpense(None, "Bill", "Bills", 25, 0, date(2025, 1, 1))
        ],
        one_off_expenses=[],
        people=[PERSON, PARTNER],
        stock=STOCK,
    )
    events = build_forecast(inputs, date(2026, 1, 1), 2)
    assert len(events) == 2


def test_stock_price_compounds_from_as_of_date():
    stock = StockAssumption("ACME", 100, date(2026, 1, 1), 10)
    expected = 100 * 1.10 ** (365 / 365.25)
    assert projected_stock_price(stock, date(2027, 1, 1)) == pytest.approx(expected)


def test_partner_income_is_forecast_as_a_separate_payslip():
    plans = [
        MonthlyIncome(None, date(2026, 1, 1), 12_000, person_id=1),
        MonthlyIncome(None, date(2026, 1, 1), 12_000, person_id=2),
    ]
    inputs = ForecastInputs(
        monthly_incomes=plans,
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[],
        people=[PERSON, PARTNER],
        stock=STOCK,
    )
    events = build_forecast(inputs, date(2026, 1, 1), 1)
    assert {event.person_id for event in events} == {1, 2}
    assert events[-1].cumulative == pytest.approx(2_000)


def test_disabled_expenses_are_excluded_from_forecast():
    inputs = ForecastInputs(
        monthly_incomes=[],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[
            RecurringExpense(None, "Optional subscription", "Other", 50, 1, date(2026, 1, 5), False)
        ],
        one_off_expenses=[
            OneOffExpense(None, "Optional holiday", "Holiday", 2_000, date(2026, 1, 10), False)
        ],
        people=[PERSON, PARTNER],
        stock=STOCK,
    )
    assert build_forecast(inputs, date(2026, 1, 1), 2) == []


def test_opening_cash_flows_through_forecast_and_monthly_rows():
    inputs = ForecastInputs(
        monthly_incomes=[
            MonthlyIncome(None, date(2026, 1, 1), 12_000, person_id=1)
        ],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[
            OneOffExpense(None, "Car", "Transport", 1_500, date(2026, 1, 10))
        ],
        people=[PERSON, PARTNER],
        stock=STOCK,
        opening_balance=1_000,
    )
    events = build_forecast(inputs, date(2026, 1, 1), 1)
    rows = monthly_forecast_rows(events, date(2026, 1, 1), 1, 1_000)

    assert events[-1].cumulative == pytest.approx(500)
    assert rows[0].spending == 1_500
    assert rows[0].income == 1_000
    assert rows[0].net_change == -500
    assert rows[0].closing_balance == 500
    assert first_negative_date(events) == date(2026, 1, 10)


def test_monthly_table_uses_calendar_months_from_the_first():
    inputs = ForecastInputs(
        monthly_incomes=[],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[
            OneOffExpense(None, "August", "Other", 50, date(2026, 8, 20)),
            OneOffExpense(None, "September", "Other", 75, date(2026, 9, 30)),
        ],
        people=[PERSON, PARTNER],
        stock=STOCK,
        opening_balance=1_000,
    )
    forecast = build_forecast(inputs, date(2026, 8, 12), 2)
    rows = monthly_forecast_rows(forecast, date(2026, 8, 12), 2, 1_000)
    assert [row.period_start for row in rows] == [
        date(2026, 8, 1),
        date(2026, 9, 1),
    ]
    assert [row.spending for row in rows] == [50, 75]
