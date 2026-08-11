from __future__ import annotations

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


def annual_income_tax(income: float, region: str = REST_OF_UK) -> float:
    """Estimate annual tax on non-savings employment income."""
    taxable = max(0.0, income - personal_allowance(income))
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


def calculate_monthly_pay(plan: MonthlyIncome, region: str = REST_OF_UK) -> PayBreakdown:
    base_pay = plan.annual_salary / 12.0
    pension = base_pay * plan.pension_percent / 100.0
    espp = base_pay * plan.espp_percent / 100.0
    gross_cash = base_pay + plan.additional_pay

    annual_regular_taxable = (
        plan.annual_salary
        - plan.annual_salary * plan.pension_percent / 100.0
        + plan.bik_monthly * 12.0
    )
    regular_tax = annual_income_tax(annual_regular_taxable, region) / 12.0
    bonus_tax = annual_income_tax(
        annual_regular_taxable + plan.additional_pay, region
    ) - annual_income_tax(annual_regular_taxable, region)
    income_tax = regular_tax + bonus_tax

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
) -> float:
    return annual_income_tax(base_annual_income + extra_income, region) - annual_income_tax(
        base_annual_income, region
    )
