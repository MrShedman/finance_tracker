from datetime import date

from finance_tracker.forecast import ForecastInputs
from finance_tracker.models import (
    MonthlyIncome,
    OneOffExpense,
    Person,
    StockAssumption,
)
from finance_tracker.scenario_store import restore_inputs, snapshot_inputs
from finance_tracker.tax import REST_OF_UK


def test_forecast_inputs_snapshot_round_trip():
    inputs = ForecastInputs(
        monthly_incomes=[
            MonthlyIncome(None, date(2026, 8, 1), 72_000, person_id=1)
        ],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[
            OneOffExpense(None, "Car", "Transport", 20_000, date(2027, 2, 1))
        ],
        people=[Person(1, "Me", REST_OF_UK, 28, True, "K11", "Plan 2", True)],
        stock=StockAssumption(
            "ACME",
            75,
            date(2026, 8, 1),
            8,
            30,
            ticker="ACME",
            quote_currency="USD",
            native_price=100,
            fx_rate_to_gbp=0.75,
            history_years=5,
        ),
        opening_espp_pots={1: 900},
        opening_balance=12_500,
    )

    restored = restore_inputs(snapshot_inputs(inputs))

    assert restored.people[0].tax_code == "K11"
    assert restored.people[0].student_loan_plan == "Plan 2"
    assert restored.people[0].postgraduate_loan is True
    assert restored.monthly_incomes[0].annual_salary == 72_000
    assert restored.one_off_expenses[0].due_date == date(2027, 2, 1)
    assert restored.opening_espp_pots == {1: 900}
    assert restored.opening_balance == 12_500
    assert restored.stock.ticker == "ACME"
    assert restored.stock.quote_currency == "USD"
    assert restored.stock.history_years == 5
