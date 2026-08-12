from __future__ import annotations

import calendar
from collections import defaultdict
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
from .tax import (
    annual_income_tax,
    calculate_monthly_pay,
    monthly_national_insurance,
    postgraduate_loan_deduction,
    student_loan_deduction,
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
    end = forecast_end(start, months)
    people = {person.id: person for person in inputs.people if person.id is not None}
    primary_id = inputs.people[0].id if inputs.people else None
    plans_by_person: dict[int, list[MonthlyIncome]] = defaultdict(list)
    for plan in sorted(inputs.monthly_incomes, key=lambda item: item.month):
        person_id = plan.person_id or primary_id
        if person_id is not None:
            plans_by_person[person_id].append(plan)

    events: list[ForecastEvent] = []
    dated_actions: list[tuple[date, int, str, object, int]] = []
    first_month = start.replace(day=1)
    for person_id, person in people.items():
        plans = plans_by_person[person_id]
        for offset in range(months + 1):
            month = add_months(first_month, offset)
            payday = pay_date(month, person.pay_day)
            plan = plan_for_month(plans, month)
            if plan and start <= payday < end:
                dated_actions.append((payday, 0, "pay", plan, person_id))

    for offering in inputs.espp_offerings:
        if start <= offering.purchase_date < end:
            dated_actions.append(
                (offering.purchase_date, 1, "espp", offering, offering.person_id)
            )
    for vest in inputs.rsu_vests:
        if start <= vest.vest_date < end:
            dated_actions.append((vest.vest_date, 2, "rsu", vest, vest.person_id))

    opening_pots = defaultdict(float)
    for person_id, amount in inputs.opening_espp_pots.items():
        opening_pots[person_id] = max(0.0, amount)
    new_pots: dict[int, float] = defaultdict(float)
    rsu_taxable_by_year: dict[tuple[int, int], float] = defaultdict(float)
    rsu_ni_by_month: dict[tuple[int, int, int], float] = defaultdict(float)

    for action_date, _, action, value, person_id in sorted(
        dated_actions, key=lambda item: (item[0], item[1], item[4])
    ):
        person = people.get(person_id)
        if not person:
            continue
        plans = plans_by_person[person_id]

        if action == "pay":
            plan = value
            assert isinstance(plan, MonthlyIncome)
            breakdown = calculate_monthly_pay(
                plan,
                person.tax_region,
                person.tax_code,
                action_date,
                person.student_loan_plan,
                person.postgraduate_loan,
            )
            new_pots[person_id] += breakdown.espp
            events.append(
                ForecastEvent(
                    action_date,
                    f"{person.name} payslip",
                    "Income",
                    breakdown.net_cash,
                    (
                        f"Gross £{breakdown.gross_cash:,.2f} · tax "
                        f"£{breakdown.income_tax:,.2f} · NI "
                        f"£{breakdown.national_insurance:,.2f} · pension "
                        f"£{breakdown.pension:,.2f} · ESPP £{breakdown.espp:,.2f}"
                        f" · loans £{breakdown.student_loan + breakdown.postgraduate_loan:,.2f}"
                    ),
                    person_id=person_id,
                )
            )
            continue

        if action == "espp":
            offering = value
            assert isinstance(offering, EsppOffering)
            opening_pot = opening_pots[person_id]
            new_pot = new_pots[person_id]
            pot = opening_pot + new_pot
            start_price = stock_price_for(inputs, offering.offering_start_date)
            end_price = stock_price_for(inputs, offering.purchase_date)
            if pot <= 0.0 or start_price <= 0.0 or end_price <= 0.0:
                detail = (
                    "Set the current company share price"
                    if start_price <= 0.0 or end_price <= 0.0
                    else "No contributions in the ESPP pot"
                )
                events.append(
                    ForecastEvent(
                        action_date,
                        f"{person.name} ESPP purchase",
                        "Equity",
                        0.0,
                        detail,
                        person_id=person_id,
                    )
                )
                continue
            purchase_price = min(start_price, end_price) * 0.85
            shares = pot / purchase_price
            market_value = shares * end_price
            value_factor = end_price / purchase_price
            event_value = opening_pot * (value_factor - 1.0) + new_pot * value_factor
            events.append(
                ForecastEvent(
                    action_date,
                    f"{person.name} ESPP shares purchased",
                    "Equity",
                    event_value,
                    (
                        f"{shares:,.3f} shares at £{purchase_price:,.2f}; "
                        f"estimated market value £{market_value:,.2f} "
                        f"(start £{start_price:,.2f}, end £{end_price:,.2f})"
                    ),
                    person_id=person_id,
                )
            )
            opening_pots[person_id] = 0.0
            new_pots[person_id] = 0.0
            continue

        vest = value
        assert isinstance(vest, RsuVest)
        plan = plan_for_month(plans, action_date.replace(day=1))
        share_price = stock_price_for(inputs, action_date)
        gross_value = vest.shares * share_price
        if plan and gross_value > 0:
            base_annual = (
                plan.annual_salary
                - plan.annual_salary * plan.pension_percent / 100.0
                + plan.bik_monthly * 12.0
            )
            year_key = (person_id, tax_year_key(action_date))
            previous_rsu = rsu_taxable_by_year[year_key]
            income_tax = annual_income_tax(
                base_annual + previous_rsu + gross_value,
                person.tax_region,
                person.tax_code,
                action_date,
            ) - annual_income_tax(
                base_annual + previous_rsu,
                person.tax_region,
                person.tax_code,
                action_date,
            )
            rsu_taxable_by_year[year_key] += gross_value

            base_monthly = plan.annual_salary / 12.0 + plan.additional_pay
            pension = plan.annual_salary / 12.0 * plan.pension_percent / 100.0
            ni_base = base_monthly - pension
            month_key = (person_id, action_date.year, action_date.month)
            prior_vests = rsu_ni_by_month[month_key]
            national_insurance = monthly_national_insurance(
                ni_base + prior_vests + gross_value,
                payment_date=action_date,
            ) - monthly_national_insurance(
                ni_base + prior_vests,
                payment_date=action_date,
            )
            student_loan = student_loan_deduction(
                ni_base + prior_vests + gross_value,
                person.student_loan_plan,
                action_date,
            ) - student_loan_deduction(
                ni_base + prior_vests,
                person.student_loan_plan,
                action_date,
            )
            postgraduate_loan = postgraduate_loan_deduction(
                ni_base + prior_vests + gross_value,
                person.postgraduate_loan,
                action_date,
            ) - postgraduate_loan_deduction(
                ni_base + prior_vests,
                person.postgraduate_loan,
                action_date,
            )
            rsu_ni_by_month[month_key] += gross_value
        else:
            income_tax = 0.0
            national_insurance = 0.0
            student_loan = 0.0
            postgraduate_loan = 0.0
        net_value = (
            gross_value
            - income_tax
            - national_insurance
            - student_loan
            - postgraduate_loan
        )
        note = f" · {vest.note}" if vest.note else ""
        detail = (
            f"{vest.shares:g} shares × estimated £{share_price:,.2f}; "
            f"estimated tax/NI £{income_tax + national_insurance:,.2f}; "
            f"loans £{student_loan + postgraduate_loan:,.2f}{note}"
            if share_price > 0
            else "Set the current company share price"
        )
        events.append(
            ForecastEvent(
                action_date,
                f"{person.name} RSU vest",
                "Equity",
                net_value,
                detail,
                person_id=person_id,
            )
        )

    for expense in inputs.recurring_expenses:
        if not expense.enabled:
            continue
        frequency = max(1, expense.frequency_months)
        occurrence = 0
        due = expense.next_due
        while due < start:
            occurrence += frequency
            due = add_months(expense.next_due, occurrence)
        while due < end:
            events.append(
                ForecastEvent(
                    due,
                    expense.name,
                    expense.category or "Recurring expense",
                    -expense.amount,
                    f"Every {frequency} month(s)",
                )
            )
            occurrence += frequency
            due = add_months(expense.next_due, occurrence)

    for expense in inputs.one_off_expenses:
        if not expense.enabled:
            continue
        if start <= expense.due_date < end:
            events.append(
                ForecastEvent(
                    expense.due_date,
                    expense.name,
                    expense.category or "One-off expense",
                    -expense.amount,
                    "One-off payment",
                )
            )

    cumulative = inputs.opening_balance
    ordered = sorted(events, key=lambda item: (item.event_date, item.amount))
    for event in ordered:
        cumulative += event.amount
        event.cumulative = cumulative
    return ordered
