from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
)

from ...database import Database
from ...forecast import pay_date
from ...models import MonthlyIncome
from ...tax import calculate_monthly_pay
from ..widgets import (
    Card,
    add_editor_status,
    button_row,
    labelled,
    money,
    money_spin,
    month_edit,
    percent_spin,
    qdate_to_date,
    set_editor_mode,
    standard_table,
    table_item,
)


def _set_date(widget, value: date) -> None:
    widget.setDate(QDate(value.year, value.month, value.day))


class IncomePanel(Card):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__(
            "Monthly income plan",
            "Choose a person and add only months that change. The latest plan carries forward.",
        )
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, MonthlyIncome] = {}
        self.person = QComboBox()
        self.month = month_edit()
        self.salary = money_spin()
        self.additional = money_spin()
        self.bik = money_spin(1_000_000)
        self.pension = percent_spin()
        self.espp = percent_spin()
        self.reload_people()

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Person", self.person), 0, 0)
        form.addWidget(labelled("Effective month", self.month), 0, 1)
        form.addWidget(labelled("Annual salary", self.salary), 0, 2)
        form.addWidget(labelled("Additional pay", self.additional), 0, 3)
        form.addWidget(labelled("BIK / month", self.bik), 0, 4)
        form.addWidget(labelled("Pension", self.pension), 0, 5)
        form.addWidget(labelled("ESPP", self.espp), 0, 6)
        self.body.addLayout(form)

        controls, save, clear, delete = button_row("Save pay plan")
        self.save_button = save
        self.delete_button = delete
        self.editor_status = add_editor_status(
            controls,
            self.person,
            self.month,
            self.salary,
            self.additional,
            self.bik,
            self.pension,
            self.espp,
        )
        save.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        delete.clicked.connect(self.delete)
        self.body.addWidget(controls)
        self.table = standard_table(
            ["Person", "Month", "Annual salary", "Extra", "BIK/mo", "Est. tax", "Est. NI", "Loans", "Pension", "ESPP", "Est. net"],
            155,
            "No monthly pay plans yet · add the first salary plan above",
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self.load_row)
        self.body.addWidget(self.table)
        note = QLabel(
            "Pension is salary sacrifice; ESPP is after tax. Student-loan deductions are estimated from NI-able monthly earnings."
        )
        note.setProperty("role", "muted")
        self.body.addWidget(note)
        set_editor_mode(self.save_button, self.delete_button, False, "pay plan")
        self.reload()

    def reload_people(self) -> None:
        selected = self.person.currentData() if self.person.count() else None
        self.person.clear()
        for person in self.database.people():
            self.person.addItem(person.name, person.id)
        index = self.person.findData(selected)
        if index >= 0:
            self.person.setCurrentIndex(index)

    def save(self) -> None:
        item = MonthlyIncome(
            id=self.selected_id,
            month=qdate_to_date(self.month.date()).replace(day=1),
            annual_salary=self.salary.value(),
            additional_pay=self.additional.value(),
            pension_percent=self.pension.value(),
            espp_percent=self.espp.value(),
            bik_monthly=self.bik.value(),
            person_id=int(self.person.currentData()),
        )
        self.database.save_monthly_income(item)
        self.clear()
        self.reload()
        self.editor_status.mark_saved("Pay plan saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.month.setDate(QDate.currentDate())
        for field in (self.salary, self.additional, self.bik, self.pension, self.espp):
            field.setValue(0)
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "pay plan")
        self.editor_status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if QMessageBox.question(self, "Delete pay plan", "Delete the selected monthly plan?") == QMessageBox.StandardButton.Yes:
            self.database.delete("monthly_income", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        people = {person.id: person for person in self.database.people()}
        rows = self.database.monthly_incomes()
        self.items = {item.id: item for item in rows if item.id is not None}
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            person = people[item.person_id]
            breakdown = calculate_monthly_pay(
                item,
                person.tax_region,
                person.tax_code,
                pay_date(item.month, person.pay_day),
                person.student_loan_plan,
                person.postgraduate_loan,
            )
            values = (
                person.name,
                item.month.strftime("%b %Y"),
                money(item.annual_salary),
                money(item.additional_pay),
                money(item.bik_monthly),
                money(breakdown.income_tax),
                money(breakdown.national_insurance),
                money(breakdown.student_loan + breakdown.postgraduate_loan),
                f"{item.pension_percent:g}%",
                f"{item.espp_percent:g}%",
                money(breakdown.net_cash),
            )
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column,
                    table_item(
                        value,
                        item.id if column == 0 else None,
                        right_aligned=column >= 2,
                    ),
                )

    def load_row(self, row: int, column: int) -> None:
        item = self.items.get(self.table.item(row, 0).data(256))
        if not item:
            return
        self.selected_id = item.id
        self.person.setCurrentIndex(self.person.findData(item.person_id))
        _set_date(self.month, item.month)
        self.salary.setValue(item.annual_salary)
        self.additional.setValue(item.additional_pay)
        self.bik.setValue(item.bik_monthly)
        self.pension.setValue(item.pension_percent)
        self.espp.setValue(item.espp_percent)
        set_editor_mode(self.save_button, self.delete_button, True, "pay plan")
        self.editor_status.mark_editing()
