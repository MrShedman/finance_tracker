from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import date

from .forecast import ForecastInputs
from .models import (
    EsppOffering,
    MonthlyIncome,
    OneOffExpense,
    Person,
    RecurringExpense,
    RsuVest,
    StockAssumption,
)


def _json_value(value):
    if isinstance(value, date):
        return value.isoformat()
    if is_dataclass(value):
        return _json_value(asdict(value))
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def snapshot_inputs(inputs: ForecastInputs) -> str:
    payload = {
        "version": 1,
        "monthly_incomes": inputs.monthly_incomes,
        "espp_offerings": inputs.espp_offerings,
        "rsu_vests": inputs.rsu_vests,
        "recurring_expenses": inputs.recurring_expenses,
        "one_off_expenses": inputs.one_off_expenses,
        "people": inputs.people,
        "stock": inputs.stock,
        "opening_espp_pots": inputs.opening_espp_pots,
        "opening_balance": inputs.opening_balance,
    }
    return json.dumps(_json_value(payload), separators=(",", ":"))


def restore_inputs(snapshot: str) -> ForecastInputs:
    payload = json.loads(snapshot)
    people = [
        Person(
            id=row.get("id"),
            name=row["name"],
            tax_region=row["tax_region"],
            pay_day=row.get("pay_day", 28),
            is_primary=row.get("is_primary", False),
            tax_code=row.get("tax_code", "1257L"),
            student_loan_plan=row.get("student_loan_plan", "None"),
            postgraduate_loan=row.get("postgraduate_loan", False),
        )
        for row in payload["people"]
    ]
    stock_row = payload["stock"]
    stock = StockAssumption(
        company_name=stock_row["company_name"],
        current_price=stock_row["current_price"],
        price_date=date.fromisoformat(stock_row["price_date"]),
        annual_appreciation=stock_row.get("annual_appreciation", 0.0),
        annual_volatility=stock_row.get("annual_volatility", 30.0),
        ticker=stock_row.get("ticker", ""),
        quote_currency=stock_row.get("quote_currency", "GBP"),
        native_price=stock_row.get("native_price", 0.0),
        fx_rate_to_gbp=stock_row.get("fx_rate_to_gbp", 1.0),
        history_years=stock_row.get("history_years", 3),
    )
    return ForecastInputs(
        monthly_incomes=[
            MonthlyIncome(
                id=row.get("id"),
                month=date.fromisoformat(row["month"]),
                annual_salary=row["annual_salary"],
                additional_pay=row.get("additional_pay", 0.0),
                pension_percent=row.get("pension_percent", 0.0),
                espp_percent=row.get("espp_percent", 0.0),
                bik_monthly=row.get("bik_monthly", 0.0),
                person_id=row.get("person_id"),
            )
            for row in payload["monthly_incomes"]
        ],
        espp_offerings=[
            EsppOffering(
                id=row.get("id"),
                person_id=row["person_id"],
                offering_start_date=date.fromisoformat(row["offering_start_date"]),
                purchase_date=date.fromisoformat(row["purchase_date"]),
            )
            for row in payload["espp_offerings"]
        ],
        rsu_vests=[
            RsuVest(
                id=row.get("id"),
                person_id=row["person_id"],
                vest_date=date.fromisoformat(row["vest_date"]),
                shares=row["shares"],
                note=row.get("note", ""),
            )
            for row in payload["rsu_vests"]
        ],
        recurring_expenses=[
            RecurringExpense(
                id=row.get("id"),
                name=row["name"],
                category=row["category"],
                amount=row["amount"],
                frequency_months=row["frequency_months"],
                next_due=date.fromisoformat(row["next_due"]),
                enabled=row.get("enabled", True),
            )
            for row in payload["recurring_expenses"]
        ],
        one_off_expenses=[
            OneOffExpense(
                id=row.get("id"),
                name=row["name"],
                category=row["category"],
                amount=row["amount"],
                due_date=date.fromisoformat(row["due_date"]),
                enabled=row.get("enabled", True),
            )
            for row in payload["one_off_expenses"]
        ],
        people=people,
        stock=stock,
        opening_espp_pots={
            int(person_id): float(amount)
            for person_id, amount in payload.get("opening_espp_pots", {}).items()
        },
        opening_balance=float(payload.get("opening_balance", 0.0)),
    )
