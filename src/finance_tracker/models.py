from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(slots=True)
class Person:
    id: int | None
    name: str
    tax_region: str
    pay_day: int = 28
    is_primary: bool = False
    tax_code: str = "1257L"
    student_loan_plan: str = "None"
    postgraduate_loan: bool = False


@dataclass(slots=True)
class CashAccount:
    id: int | None
    name: str
    balance: float
    enabled: bool = True


@dataclass(slots=True)
class SavedScenario:
    id: int | None
    name: str
    snapshot: str
    created_at: str = ""


@dataclass(slots=True)
class StockAssumption:
    company_name: str
    current_price: float
    price_date: date
    annual_appreciation: float = 0.0
    annual_volatility: float = 30.0
    ticker: str = ""
    quote_currency: str = "GBP"
    native_price: float = 0.0
    fx_rate_to_gbp: float = 1.0
    history_years: int = 3


@dataclass(slots=True)
class StockPrice:
    ticker: str
    price_date: date
    native_close: float
    gbp_close: float
    fx_rate_to_gbp: float


@dataclass(slots=True)
class MonthlyIncome:
    id: int | None
    month: date
    annual_salary: float
    additional_pay: float = 0.0
    pension_percent: float = 0.0
    espp_percent: float = 0.0
    bik_monthly: float = 0.0
    person_id: int | None = None


@dataclass(slots=True)
class EsppOffering:
    id: int | None
    person_id: int
    offering_start_date: date
    purchase_date: date


@dataclass(slots=True)
class RsuVest:
    id: int | None
    person_id: int
    vest_date: date
    shares: float
    note: str = ""


@dataclass(slots=True)
class RecurringExpense:
    id: int | None
    name: str
    category: str
    amount: float
    frequency_months: int
    next_due: date
    enabled: bool = True


@dataclass(slots=True)
class OneOffExpense:
    id: int | None
    name: str
    category: str
    amount: float
    due_date: date
    enabled: bool = True


@dataclass(slots=True)
class PayBreakdown:
    gross_cash: float
    pension: float
    taxable_income: float
    income_tax: float
    national_insurance: float
    espp: float
    student_loan: float
    postgraduate_loan: float
    net_cash: float


@dataclass(slots=True)
class ForecastEvent:
    event_date: date
    label: str
    category: str
    amount: float
    detail: str = ""
    cumulative: float = 0.0
    person_id: int | None = None
