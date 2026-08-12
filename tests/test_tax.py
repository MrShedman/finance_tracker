from datetime import date

import pytest

from finance_tracker.models import MonthlyIncome
from finance_tracker.tax import (
    SCOTLAND,
    annual_income_tax,
    calculate_monthly_pay,
    coded_allowance,
    monthly_national_insurance,
    normalise_tax_code,
    personal_allowance,
    postgraduate_loan_deduction,
    rules_for_date,
    student_loan_deduction,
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


def test_numeric_and_k_tax_codes_change_the_coded_allowance():
    assert coded_allowance("1257L") == 12_570
    assert coded_allowance("K11") == -110
    assert normalise_tax_code("s1257l m1") == "1257L"
    assert annual_income_tax(30_000, tax_code="1257L") == pytest.approx(3_486)
    assert annual_income_tax(12_000, tax_code="K11") == pytest.approx(2_422)


def test_common_special_tax_codes():
    assert annual_income_tax(30_000, tax_code="BR") == 6_000
    assert annual_income_tax(30_000, tax_code="D0") == 12_000
    assert annual_income_tax(30_000, tax_code="NT") == 0
    assert annual_income_tax(30_000, tax_code="0T") == 6_000
    assert annual_income_tax(30_000, SCOTLAND, "SD0") == 6_300
    assert annual_income_tax(30_000, SCOTLAND, "SD3") == 14_400


def test_k_code_monthly_tax_is_capped_at_half_of_gross_pay():
    plan = MonthlyIncome(None, date(2026, 8, 1), annual_salary=12_000)
    pay = calculate_monthly_pay(plan, tax_code="K9999")
    assert pay.income_tax == 500


def test_tax_rules_are_selected_from_the_payment_tax_year():
    assert rules_for_date(date(2026, 4, 5)).tax_year == 2025
    assert rules_for_date(date(2026, 4, 6)).tax_year == 2026
    income = 12_570 + 3_000
    old_tax = annual_income_tax(income, SCOTLAND, payment_date=date(2026, 4, 5))
    new_tax = annual_income_tax(income, SCOTLAND, payment_date=date(2026, 4, 6))
    assert old_tax != new_tax


def test_student_and_postgraduate_loan_deductions_use_yearly_thresholds():
    assert student_loan_deduction(3_000, "Plan 2", date(2026, 4, 5)) == 56
    assert student_loan_deduction(3_000, "Plan 2", date(2026, 4, 6)) == 49
    assert student_loan_deduction(3_000, "Plan 5", date(2026, 4, 5)) == 0
    assert student_loan_deduction(3_000, "Plan 5", date(2026, 4, 6)) == 82
    assert postgraduate_loan_deduction(3_000, True, date(2026, 4, 6)) == 75


def test_monthly_pay_includes_both_loan_types():
    plan = MonthlyIncome(None, date(2026, 8, 1), annual_salary=36_000)
    pay = calculate_monthly_pay(
        plan,
        payment_date=date(2026, 8, 28),
        student_loan_plan="Plan 2",
        postgraduate_loan=True,
    )
    assert pay.student_loan == 49
    assert pay.postgraduate_loan == 75
