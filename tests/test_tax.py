from datetime import date

import pytest

from finance_tracker.models import MonthlyIncome
from finance_tracker.tax import (
    SCOTLAND,
    annual_income_tax,
    calculate_monthly_pay,
    monthly_national_insurance,
    personal_allowance,
)


def test_personal_allowance_tapers_after_100k():
    assert personal_allowance(100_000) == 12_570
    assert personal_allowance(110_000) == 7_570
    assert personal_allowance(125_140) == 0


def test_rest_of_uk_income_tax_bands():
    assert annual_income_tax(12_570) == 0
    assert annual_income_tax(50_270) == pytest.approx(7_540)
    assert annual_income_tax(100_000) == pytest.approx(27_432)


def test_scottish_starter_band():
    assert annual_income_tax(12_570 + 3_967, SCOTLAND) == pytest.approx(753.73)


def test_monthly_employee_ni_category_a():
    assert monthly_national_insurance(1_048) == 0
    assert monthly_national_insurance(5_000) == pytest.approx(267.50)


def test_pay_breakdown_salary_sacrifice_and_espp():
    plan = MonthlyIncome(
        None,
        date(2026, 8, 1),
        annual_salary=60_000,
        pension_percent=5,
        espp_percent=10,
    )
    pay = calculate_monthly_pay(plan)
    assert pay.gross_cash == 5_000
    assert pay.pension == 250
    assert pay.espp == 500
    assert pay.income_tax == pytest.approx(852.6666667)
    assert pay.national_insurance == pytest.approx(262.50)
    assert pay.net_cash == pytest.approx(3_134.8333333)
