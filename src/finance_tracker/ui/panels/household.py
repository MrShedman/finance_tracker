from __future__ import annotations

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QWidget,
)

from ...database import Database
from ...models import CashAccount
from ...tax import (
    REST_OF_UK,
    SCOTLAND,
    STUDENT_LOAN_PLANS,
    normalise_tax_code,
)
from ..widgets import (
    Card,
    add_editor_status,
    button_row,
    checkable_item,
    labelled,
    money,
    money_spin,
    set_editor_mode,
    set_row_muted,
    standard_table,
    table_item,
)


class HouseholdPanel(Card):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__(
            "Household",
            "PAYE is estimated per person; enabled cash accounts set the forecast's opening balance.",
        )
        self.database = database
        self.name_fields: dict[int, QLineEdit] = {}
        self.region_fields: dict[int, QComboBox] = {}
        self.pay_day_fields: dict[int, QSpinBox] = {}
        self.tax_code_fields: dict[int, QLineEdit] = {}
        self.student_loan_fields: dict[int, QComboBox] = {}
        self.postgraduate_loan_fields: dict[int, QCheckBox] = {}
        self.selected_cash_id: int | None = None
        self.cash_items: dict[int, CashAccount] = {}

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(10)
        for row, person in enumerate(database.people()):
            assert person.id is not None
            role = QLabel("PRIMARY" if person.is_primary else "PARTNER")
            role.setProperty("role", "fieldLabel")
            name = QLineEdit(person.name)
            region = QComboBox()
            region.addItems((REST_OF_UK, SCOTLAND))
            region.setCurrentText(person.tax_region)
            pay_day = QSpinBox()
            pay_day.setRange(1, 31)
            pay_day.setPrefix("Day ")
            pay_day.setValue(person.pay_day)
            tax_code = QLineEdit(person.tax_code)
            tax_code.setPlaceholderText("1257L")
            tax_code.setMaxLength(12)
            student_loan = QComboBox()
            student_loan.addItems(STUDENT_LOAN_PLANS)
            student_loan.setCurrentText(person.student_loan_plan)
            postgraduate_loan = QCheckBox("Postgrad")
            postgraduate_loan.setChecked(person.postgraduate_loan)
            loan_container = QWidget()
            loan_layout = QHBoxLayout(loan_container)
            loan_layout.setContentsMargins(0, 0, 0, 0)
            loan_layout.setSpacing(6)
            loan_layout.addWidget(student_loan)
            loan_layout.addWidget(postgraduate_loan)
            self.name_fields[person.id] = name
            self.region_fields[person.id] = region
            self.pay_day_fields[person.id] = pay_day
            self.tax_code_fields[person.id] = tax_code
            self.student_loan_fields[person.id] = student_loan
            self.postgraduate_loan_fields[person.id] = postgraduate_loan
            form.addWidget(role, row, 0)
            form.addWidget(labelled("Name", name), row, 1)
            form.addWidget(labelled("Tax region", region), row, 2)
            form.addWidget(labelled("Tax code", tax_code), row, 3)
            form.addWidget(labelled("Student loans", loan_container), row, 4)
            form.addWidget(labelled("Pay day", pay_day), row, 5)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(2, 2)
        self.body.addLayout(form)
        controls, save, _, _ = button_row("Save household")
        self.household_save = save
        controls.layout().itemAt(1).widget().hide()
        controls.layout().itemAt(3).widget().hide()
        save.clicked.connect(self.save)
        household_fields = (
            *self.name_fields.values(),
            *self.region_fields.values(),
            *self.tax_code_fields.values(),
            *self.student_loan_fields.values(),
            *self.postgraduate_loan_fields.values(),
            *self.pay_day_fields.values(),
        )
        self.household_status = add_editor_status(controls, *household_fields)
        self.body.addWidget(controls)

        cash_title = QLabel("OPENING CASH ACCOUNTS")
        cash_title.setProperty("role", "fieldLabel")
        self.body.addWidget(cash_title)
        self.cash_name = QLineEdit()
        self.cash_name.setPlaceholderText("e.g. Current account")
        self.cash_balance = money_spin(100_000_000)
        cash_form = QGridLayout()
        cash_form.setContentsMargins(0, 0, 0, 0)
        cash_form.setHorizontalSpacing(8)
        cash_form.addWidget(labelled("Account", self.cash_name), 0, 0)
        cash_form.addWidget(labelled("Current balance", self.cash_balance), 0, 1)
        cash_form.setColumnStretch(0, 2)
        cash_form.setColumnStretch(1, 1)
        self.body.addLayout(cash_form)
        cash_controls, cash_save, cash_clear, cash_delete = button_row(
            "Save account"
        )
        self.cash_save_button = cash_save
        self.cash_delete_button = cash_delete
        self.cash_status = add_editor_status(
            cash_controls, self.cash_name, self.cash_balance
        )
        cash_save.clicked.connect(self.save_cash)
        cash_clear.clicked.connect(self.clear_cash)
        cash_delete.clicked.connect(self.delete_cash)
        self.body.addWidget(cash_controls)
        self.cash_table = standard_table(
            ["On", "Account", "Balance"],
            82,
            "No cash accounts yet · add the account balances included in your forecast",
        )
        self.cash_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.cash_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.cash_table.cellClicked.connect(self.load_cash)
        self.cash_table.itemChanged.connect(self.toggle_cash)
        self.body.addWidget(self.cash_table)
        set_editor_mode(
            self.cash_save_button, self.cash_delete_button, False, "account"
        )
        self.reload_cash()

    def save(self) -> None:
        for person in self.database.people():
            assert person.id is not None
            person.name = self.name_fields[person.id].text().strip() or (
                "Me" if person.is_primary else "Partner"
            )
            person.tax_region = self.region_fields[person.id].currentText()
            person.pay_day = self.pay_day_fields[person.id].value()
            person.tax_code = normalise_tax_code(
                self.tax_code_fields[person.id].text()
            )
            self.tax_code_fields[person.id].setText(person.tax_code)
            person.student_loan_plan = self.student_loan_fields[
                person.id
            ].currentText()
            person.postgraduate_loan = self.postgraduate_loan_fields[
                person.id
            ].isChecked()
            self.database.save_person(person)
        self.household_status.mark_saved("Household saved")
        self.changed.emit()

    def save_cash(self) -> None:
        name = self.cash_name.text().strip()
        if not name:
            QMessageBox.information(self, "Account name needed", "Enter an account name.")
            return
        enabled = (
            self.cash_items[self.selected_cash_id].enabled
            if self.selected_cash_id in self.cash_items
            else True
        )
        self.database.save_cash_account(
            CashAccount(
                self.selected_cash_id,
                name,
                self.cash_balance.value(),
                enabled,
            )
        )
        self.clear_cash()
        self.reload_cash()
        self.cash_status.mark_saved("Account saved")
        self.changed.emit()

    def clear_cash(self) -> None:
        self.selected_cash_id = None
        self.cash_name.clear()
        self.cash_balance.setValue(0)
        self.cash_table.clearSelection()
        set_editor_mode(
            self.cash_save_button, self.cash_delete_button, False, "account"
        )
        self.cash_status.mark_clean()

    def delete_cash(self) -> None:
        if self.selected_cash_id is None:
            return
        if QMessageBox.question(
            self,
            "Delete account",
            "Delete the selected opening cash account?",
        ) == QMessageBox.StandardButton.Yes:
            self.database.delete("cash_accounts", self.selected_cash_id)
            self.clear_cash()
            self.reload_cash()
            self.changed.emit()

    def reload_cash(self) -> None:
        rows = self.database.cash_accounts()
        self.cash_items = {item.id: item for item in rows if item.id is not None}
        self.cash_table.blockSignals(True)
        self.cash_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            assert item.id is not None
            self.cash_table.setItem(row, 0, checkable_item(item.enabled, item.id))
            self.cash_table.setItem(row, 1, table_item(item.name))
            self.cash_table.setItem(
                row, 2, table_item(money(item.balance), right_aligned=True)
            )
            set_row_muted(self.cash_table, row, not item.enabled)
        self.cash_table.blockSignals(False)

    def toggle_cash(self, table_item) -> None:
        if table_item.column() != 0:
            return
        item = self.cash_items.get(table_item.data(Qt.ItemDataRole.UserRole))
        if not item:
            return
        enabled = table_item.checkState() == Qt.CheckState.Checked
        if item.enabled != enabled:
            item.enabled = enabled
            self.database.save_cash_account(item)
            set_row_muted(self.cash_table, table_item.row(), not enabled)
            self.changed.emit()

    def load_cash(self, row: int, column: int) -> None:
        item = self.cash_items.get(
            self.cash_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        )
        if not item:
            return
        self.selected_cash_id = item.id
        self.cash_name.setText(item.name)
        self.cash_balance.setValue(item.balance)
        set_editor_mode(
            self.cash_save_button, self.cash_delete_button, True, "account"
        )
        self.cash_status.mark_editing()
