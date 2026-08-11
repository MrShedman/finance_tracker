from __future__ import annotations

import re
from dataclasses import dataclass

from .models import MonthlyIncome, PayBreakdown


REST_OF_UK = "England, Wales & Northern Ireland"
SCOTLAND = "Scotland"


@dataclass(frozen=True, slots=True)
class TaxRules:
    """2026/27 employment Income Tax and employee Class 1 NI assumptions."""

    personal_allowance: float = 12_570.0
    allowance_taper_start: float = 100_000.0
    ni_primary_monthly: float = 1_048.0
    ni_upper_monthly: float = 4_189.0
    ni_main_rate: float = 0.08
    ni_upper_rate: float = 0.02


RULES = TaxRules()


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


def personal_allowance(adjusted_net_income: float, rules: TaxRules = RULES) -> float:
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
) -> float:
    """Estimate annual tax on non-savings employment income."""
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
        allowance = personal_allowance(income)
    taxable = max(0.0, income - allowance)
    if region == SCOTLAND:
        bands = (
            (3_967.0, 0.19),
            (16_956.0, 0.20),
            (31_092.0, 0.21),
            (62_430.0, 0.42),
            (125_140.0, 0.45),
            (None, 0.48),
        )
    else:
        bands = (
            (37_700.0, 0.20),
            (125_140.0, 0.40),
            (None, 0.45),
        )
    return _banded_tax(taxable, bands)


def monthly_national_insurance(earnings: float, rules: TaxRules = RULES) -> float:
    earnings = max(0.0, earnings)
    main_band = max(0.0, min(earnings, rules.ni_upper_monthly) - rules.ni_primary_monthly)
    upper_band = max(0.0, earnings - rules.ni_upper_monthly)
    return main_band * rules.ni_main_rate + upper_band * rules.ni_upper_rate


def calculate_monthly_pay(
    plan: MonthlyIncome,
    region: str = REST_OF_UK,
    tax_code: str | None = None,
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
        annual_regular_taxable, region, tax_code
    ) / 12.0
    bonus_tax = annual_income_tax(
        annual_regular_taxable + plan.additional_pay, region, tax_code
    ) - annual_income_tax(annual_regular_taxable, region, tax_code)
    income_tax = regular_tax + bonus_tax
    if tax_code and normalise_tax_code(tax_code).startswith("K"):
        income_tax = min(income_tax, gross_cash * 0.5)

    ni_earnings = gross_cash - pension
    national_insurance = monthly_national_insurance(ni_earnings)
    taxable_income = gross_cash - pension + plan.bik_monthly
    net_cash = gross_cash - pension - income_tax - national_insurance - espp
    return PayBreakdown(
        gross_cash=gross_cash,
        pension=pension,
        taxable_income=taxable_income,
        income_tax=income_tax,
        national_insurance=national_insurance,
        espp=espp,
        net_cash=net_cash,
    )


def marginal_employment_tax(
    base_annual_income: float,
    extra_income: float,
    region: str = REST_OF_UK,
    tax_code: str | None = None,
) -> float:
    return annual_income_tax(
        base_annual_income + extra_income, region, tax_code
    ) - annual_income_tax(
        base_annual_income, region, tax_code
    )
