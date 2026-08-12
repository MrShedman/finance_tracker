from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date

from .models import MonthlyIncome, PayBreakdown


REST_OF_UK = "England, Wales & Northern Ireland"
SCOTLAND = "Scotland"
NO_STUDENT_LOAN = "None"
STUDENT_LOAN_PLANS = (NO_STUDENT_LOAN, "Plan 1", "Plan 2", "Plan 4", "Plan 5")


@dataclass(frozen=True, slots=True)
class TaxRules:
    tax_year: int
    personal_allowance: float
    allowance_taper_start: float
    rest_of_uk_bands: tuple[tuple[float | None, float], ...]
    scottish_bands: tuple[tuple[float | None, float], ...]
    ni_primary_monthly: float
    ni_upper_monthly: float
    ni_main_rate: float
    ni_upper_rate: float
    student_loan_monthly: dict[str, float]
    postgraduate_monthly: float


RULES_BY_YEAR = {
    2025: TaxRules(
        tax_year=2025,
        personal_allowance=12_570.0,
        allowance_taper_start=100_000.0,
        rest_of_uk_bands=((37_700.0, 0.20), (125_140.0, 0.40), (None, 0.45)),
        scottish_bands=(
            (2_827.0, 0.19),
            (14_921.0, 0.20),
            (31_092.0, 0.21),
            (62_430.0, 0.42),
            (125_140.0, 0.45),
            (None, 0.48),
        ),
        ni_primary_monthly=1_048.0,
        ni_upper_monthly=4_189.0,
        ni_main_rate=0.08,
        ni_upper_rate=0.02,
        student_loan_monthly={
            "Plan 1": 2_172.08,
            "Plan 2": 2_372.50,
            "Plan 4": 2_728.75,
        },
        postgraduate_monthly=1_750.0,
    ),
    2026: TaxRules(
        tax_year=2026,
        personal_allowance=12_570.0,
        allowance_taper_start=100_000.0,
        rest_of_uk_bands=((37_700.0, 0.20), (125_140.0, 0.40), (None, 0.45)),
        scottish_bands=(
            (3_967.0, 0.19),
            (16_956.0, 0.20),
            (31_092.0, 0.21),
            (62_430.0, 0.42),
            (125_140.0, 0.45),
            (None, 0.48),
        ),
        ni_primary_monthly=1_048.0,
        ni_upper_monthly=4_189.0,
        ni_main_rate=0.08,
        ni_upper_rate=0.02,
        student_loan_monthly={
            "Plan 1": 2_241.66,
            "Plan 2": 2_448.75,
            "Plan 4": 2_816.25,
            "Plan 5": 2_083.33,
        },
        postgraduate_monthly=1_750.0,
    ),
}
RULES = RULES_BY_YEAR[2026]


def tax_year_start(value: date) -> int:
    return value.year if value >= date(value.year, 4, 6) else value.year - 1


def rules_for_date(value: date | None = None) -> TaxRules:
    year = tax_year_start(value or date(2026, 4, 6))
    available = sorted(RULES_BY_YEAR)
    selected = max((item for item in available if item <= year), default=available[0])
    return RULES_BY_YEAR[selected]


def uses_carried_forward_rules(value: date) -> bool:
    return tax_year_start(value) not in RULES_BY_YEAR


def _banded_tax(taxable: float, bands: tuple[tuple[float | None, float], ...]) -> float:
    tax = 0.0
    lower = 0.0
    for upper, rate in bands:
        if taxable <= lower:
            break
        amount = taxable - lower if upper is None else min(taxable, upper) - lower
        tax += max(0.0, amount) * rate
        if upper is None:
            break
        lower = upper
    return tax


def personal_allowance(
    adjusted_net_income: float,
    rules: TaxRules = RULES,
) -> float:
    reduction = max(0.0, adjusted_net_income - rules.allowance_taper_start) / 2.0
    return max(0.0, rules.personal_allowance - reduction)


def normalise_tax_code(tax_code: str) -> str:
    code = tax_code.upper().replace(" ", "") or "1257L"
    for suffix in ("W1", "M1", "X"):
        if code.endswith(suffix):
            code = code[: -len(suffix)]
    if code.startswith(("S", "C")) and len(code) > 1:
        code = code[1:]
    return code


def coded_allowance(tax_code: str) -> float | None:
    code = normalise_tax_code(tax_code)
    k_match = re.fullmatch(r"K(\d+)", code)
    if k_match:
        return -float(k_match.group(1)) * 10.0
    suffix_match = re.fullmatch(r"(\d+)[LMNPTY]", code)
    if suffix_match:
        return float(suffix_match.group(1)) * 10.0
    return None


def annual_income_tax(
    income: float,
    region: str = REST_OF_UK,
    tax_code: str | None = None,
    payment_date: date | None = None,
) -> float:
    """Estimate annual tax on non-savings employment income."""
    rules = rules_for_date(payment_date)
    code = normalise_tax_code(tax_code) if tax_code else ""
    if code == "NT":
        return 0.0
    special_rates = (
        {"BR": 0.20, "D0": 0.21, "D1": 0.42, "D2": 0.45, "D3": 0.48}
        if region == SCOTLAND
        else {"BR": 0.20, "D0": 0.40, "D1": 0.45}
    )
    if code in special_rates:
        return max(0.0, income) * special_rates[code]

    allowance = coded_allowance(code) if code else None
    if allowance is None:
        allowance = personal_allowance(income, rules)
    taxable = max(0.0, income - allowance)
    bands = rules.scottish_bands if region == SCOTLAND else rules.rest_of_uk_bands
    return _banded_tax(taxable, bands)


def monthly_national_insurance(
    earnings: float,
    rules: TaxRules | None = None,
    payment_date: date | None = None,
) -> float:
    rules = rules or rules_for_date(payment_date)
    earnings = max(0.0, earnings)
    main_band = max(
        0.0,
        min(earnings, rules.ni_upper_monthly) - rules.ni_primary_monthly,
    )
    upper_band = max(0.0, earnings - rules.ni_upper_monthly)
    return main_band * rules.ni_main_rate + upper_band * rules.ni_upper_rate


def student_loan_deduction(
    earnings: float,
    plan: str = NO_STUDENT_LOAN,
    payment_date: date | None = None,
) -> float:
    threshold = rules_for_date(payment_date).student_loan_monthly.get(plan)
    if threshold is None:
        return 0.0
    return float(math.floor(max(0.0, earnings - threshold) * 0.09))


def postgraduate_loan_deduction(
    earnings: float,
    enabled: bool = False,
    payment_date: date | None = None,
) -> float:
    if not enabled:
        return 0.0
    threshold = rules_for_date(payment_date).postgraduate_monthly
    return float(math.floor(max(0.0, earnings - threshold) * 0.06))


def calculate_monthly_pay(
    plan: MonthlyIncome,
    region: str = REST_OF_UK,
    tax_code: str | None = None,
    payment_date: date | None = None,
    student_loan_plan: str = NO_STUDENT_LOAN,
    postgraduate_loan: bool = False,
) -> PayBreakdown:
    base_pay = plan.annual_salary / 12.0
    pension = base_pay * plan.pension_percent / 100.0
    espp = base_pay * plan.espp_percent / 100.0
    gross_cash = base_pay + plan.additional_pay

    annual_regular_taxable = (
        plan.annual_salary
        - plan.annual_salary * plan.pension_percent / 100.0
        + plan.bik_monthly * 12.0
    )
    regular_tax = annual_income_tax(
        annual_regular_taxable,
        region,
        tax_code,
        payment_date,
    ) / 12.0
    bonus_tax = annual_income_tax(
        annual_regular_taxable + plan.additional_pay,
        region,
        tax_code,
        payment_date,
    ) - annual_income_tax(
        annual_regular_taxable,
        region,
        tax_code,
        payment_date,
    )
    income_tax = regular_tax + bonus_tax
    if tax_code and normalise_tax_code(tax_code).startswith("K"):
        income_tax = min(income_tax, gross_cash * 0.5)

    ni_earnings = gross_cash - pension
    national_insurance = monthly_national_insurance(
        ni_earnings,
        payment_date=payment_date,
    )
    student_loan = student_loan_deduction(
        ni_earnings,
        student_loan_plan,
        payment_date,
    )
    postgraduate = postgraduate_loan_deduction(
        ni_earnings,
        postgraduate_loan,
        payment_date,
    )
    taxable_income = gross_cash - pension + plan.bik_monthly
    net_cash = (
        gross_cash
        - pension
        - income_tax
        - national_insurance
        - espp
        - student_loan
        - postgraduate
    )
    return PayBreakdown(
        gross_cash=gross_cash,
        pension=pension,
        taxable_income=taxable_income,
        income_tax=income_tax,
        national_insurance=national_insurance,
        espp=espp,
        student_loan=student_loan,
        postgraduate_loan=postgraduate,
        net_cash=net_cash,
    )


def marginal_employment_tax(
    base_annual_income: float,
    extra_income: float,
    region: str = REST_OF_UK,
    tax_code: str | None = None,
    payment_date: date | None = None,
) -> float:
    return annual_income_tax(
        base_annual_income + extra_income,
        region,
        tax_code,
        payment_date,
    ) - annual_income_tax(
        base_annual_income,
        region,
        tax_code,
        payment_date,
    )
