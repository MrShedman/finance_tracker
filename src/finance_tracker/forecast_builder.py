from __future__ import annotations

from collections import defaultdict
from datetime import date

from .forecast import (
    ForecastInputs,
    add_months,
    forecast_end,
    pay_date,
    plan_for_month,
    stock_price_for,
    tax_year_key,
)
from .models import EsppOffering, ForecastEvent, MonthlyIncome, RsuVest
from .tax import (
    annual_income_tax,
    calculate_monthly_pay,
    monthly_national_insurance,
    postgraduate_loan_deduction,
    student_loan_deduction,
)

Action = tuple[date, int, str, object, int]


class ForecastBuilder:
    """Builds ordered cash events while tracking ESPP pots and vest taxation."""

    def __init__(
        self, inputs: ForecastInputs, start: date, months: int
    ) -> None:
        self.inputs = inputs
        self.start = start
        self.months = months
        self.end = forecast_end(start, months)
        self.people = {
            person.id: person for person in inputs.people if person.id is not None
        }
        primary_id = inputs.people[0].id if inputs.people else None
        self.plans_by_person: dict[int, list[MonthlyIncome]] = defaultdict(list)
        for plan in sorted(inputs.monthly_incomes, key=lambda item: item.month):
            person_id = plan.person_id or primary_id
            if person_id is not None:
                self.plans_by_person[person_id].append(plan)

        self.opening_pots = defaultdict(float)
        for person_id, amount in inputs.opening_espp_pots.items():
            self.opening_pots[person_id] = max(0.0, amount)
        self.new_pots: dict[int, float] = defaultdict(float)
        self.rsu_taxable_by_year: dict[tuple[int, int], float] = defaultdict(float)
        self.rsu_ni_by_month: dict[tuple[int, int, int], float] = defaultdict(float)

    def build(self) -> list[ForecastEvent]:
        events: list[ForecastEvent] = []
        for action_date, _, kind, value, person_id in sorted(
            self._dated_actions(), key=lambda item: (item[0], item[1], item[4])
        ):
            person = self.people.get(person_id)
            if not person:
                continue
            if kind == "pay":
                events.append(self._pay_event(action_date, value, person_id))
            elif kind == "espp":
                events.append(self._espp_event(action_date, value, person_id))
            else:
                events.append(self._rsu_event(action_date, value, person_id))

        events.extend(self._expense_events())
        return self._apply_cumulative_balance(events)

    def _dated_actions(self) -> list[Action]:
        actions: list[Action] = []
        first_month = self.start.replace(day=1)
        for person_id, person in self.people.items():
            plans = self.plans_by_person[person_id]
            for offset in range(self.months + 1):
                month = add_months(first_month, offset)
                payday = pay_date(month, person.pay_day)
                plan = plan_for_month(plans, month)
                if plan and self.start <= payday < self.end:
                    actions.append((payday, 0, "pay", plan, person_id))

        actions.extend(
            (offering.purchase_date, 1, "espp", offering, offering.person_id)
            for offering in self.inputs.espp_offerings
            if self.start <= offering.purchase_date < self.end
        )
        actions.extend(
            (vest.vest_date, 2, "rsu", vest, vest.person_id)
            for vest in self.inputs.rsu_vests
            if self.start <= vest.vest_date < self.end
        )
        return actions

    def _pay_event(
        self, action_date: date, value: object, person_id: int
    ) -> ForecastEvent:
        plan = value
        assert isinstance(plan, MonthlyIncome)
        person = self.people[person_id]
        breakdown = calculate_monthly_pay(
            plan,
            person.tax_region,
            person.tax_code,
            action_date,
            person.student_loan_plan,
            person.postgraduate_loan,
        )
        self.new_pots[person_id] += breakdown.espp
        return ForecastEvent(
            action_date,
            f"{person.name} payslip",
            "Income",
            breakdown.net_cash,
            (
                f"Gross £{breakdown.gross_cash:,.2f} · tax "
                f"£{breakdown.income_tax:,.2f} · NI "
                f"£{breakdown.national_insurance:,.2f} · pension "
                f"£{breakdown.pension:,.2f} · ESPP £{breakdown.espp:,.2f}"
                f" · loans "
                f"£{breakdown.student_loan + breakdown.postgraduate_loan:,.2f}"
            ),
            person_id=person_id,
        )

    def _espp_event(
        self, action_date: date, value: object, person_id: int
    ) -> ForecastEvent:
        offering = value
        assert isinstance(offering, EsppOffering)
        person = self.people[person_id]
        opening_pot = self.opening_pots[person_id]
        new_pot = self.new_pots[person_id]
        pot = opening_pot + new_pot
        start_price = stock_price_for(self.inputs, offering.offering_start_date)
        end_price = stock_price_for(self.inputs, offering.purchase_date)
        if pot <= 0.0 or start_price <= 0.0 or end_price <= 0.0:
            detail = (
                "Set the current company share price"
                if start_price <= 0.0 or end_price <= 0.0
                else "No contributions in the ESPP pot"
            )
            return ForecastEvent(
                action_date,
                f"{person.name} ESPP purchase",
                "Equity",
                0.0,
                detail,
                person_id=person_id,
            )

        purchase_price = min(start_price, end_price) * 0.85
        shares = pot / purchase_price
        market_value = shares * end_price
        value_factor = end_price / purchase_price
        event_value = opening_pot * (value_factor - 1.0) + new_pot * value_factor
        self.opening_pots[person_id] = 0.0
        self.new_pots[person_id] = 0.0
        return ForecastEvent(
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

    def _rsu_event(
        self, action_date: date, value: object, person_id: int
    ) -> ForecastEvent:
        vest = value
        assert isinstance(vest, RsuVest)
        person = self.people[person_id]
        plans = self.plans_by_person[person_id]
        plan = plan_for_month(plans, action_date.replace(day=1))
        share_price = stock_price_for(self.inputs, action_date)
        gross_value = vest.shares * share_price
        income_tax = national_insurance = student_loan = postgraduate_loan = 0.0

        if plan and gross_value > 0:
            base_annual = (
                plan.annual_salary
                - plan.annual_salary * plan.pension_percent / 100.0
                + plan.bik_monthly * 12.0
            )
            year_key = (person_id, tax_year_key(action_date))
            previous_rsu = self.rsu_taxable_by_year[year_key]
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
            self.rsu_taxable_by_year[year_key] += gross_value

            base_monthly = plan.annual_salary / 12.0 + plan.additional_pay
            pension = plan.annual_salary / 12.0 * plan.pension_percent / 100.0
            ni_base = base_monthly - pension
            month_key = (person_id, action_date.year, action_date.month)
            prior_vests = self.rsu_ni_by_month[month_key]
            national_insurance = monthly_national_insurance(
                ni_base + prior_vests + gross_value, payment_date=action_date
            ) - monthly_national_insurance(
                ni_base + prior_vests, payment_date=action_date
            )
            student_loan = student_loan_deduction(
                ni_base + prior_vests + gross_value,
                person.student_loan_plan,
                action_date,
            ) - student_loan_deduction(
                ni_base + prior_vests, person.student_loan_plan, action_date
            )
            postgraduate_loan = postgraduate_loan_deduction(
                ni_base + prior_vests + gross_value,
                person.postgraduate_loan,
                action_date,
            ) - postgraduate_loan_deduction(
                ni_base + prior_vests, person.postgraduate_loan, action_date
            )
            self.rsu_ni_by_month[month_key] += gross_value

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
        return ForecastEvent(
            action_date,
            f"{person.name} RSU vest",
            "Equity",
            net_value,
            detail,
            person_id=person_id,
        )

    def _expense_events(self) -> list[ForecastEvent]:
        events: list[ForecastEvent] = []
        for expense in self.inputs.recurring_expenses:
            if not expense.enabled:
                continue
            frequency = max(1, expense.frequency_months)
            occurrence = 0
            due = expense.next_due
            while due < self.start:
                occurrence += frequency
                due = add_months(expense.next_due, occurrence)
            while due < self.end:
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

        events.extend(
            ForecastEvent(
                expense.due_date,
                expense.name,
                expense.category or "One-off expense",
                -expense.amount,
                "One-off payment",
            )
            for expense in self.inputs.one_off_expenses
            if expense.enabled and self.start <= expense.due_date < self.end
        )
        return events

    def _apply_cumulative_balance(
        self, events: list[ForecastEvent]
    ) -> list[ForecastEvent]:
        cumulative = self.inputs.opening_balance
        ordered = sorted(events, key=lambda item: (item.event_date, item.amount))
        for event in ordered:
            cumulative += event.amount
            event.cumulative = cumulative
        return ordered
