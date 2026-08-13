from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
)

from ...database import Database
from ...models import OneOffExpense, RecurringExpense
from ..widgets import (
    Card,
    add_editor_status,
    button_row,
    checkable_item,
    date_edit,
    labelled,
    money,
    money_spin,
    qdate_to_date,
    set_editor_mode,
    set_row_muted,
    standard_table,
    table_item,
)


def _set_date(widget, value: date) -> None:
    widget.setDate(QDate(value.year, value.month, value.day))


class RecurringExpensePanel(Card):
    changed = Signal()
    CATEGORIES = ("Mortgage", "Bills", "Food", "Transport", "Insurance", "Subscriptions", "Other")

    def __init__(self, database: Database) -> None:
        super().__init__("Recurring outgoings", "Monthly bills, annual insurance and everything between.")
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, RecurringExpense] = {}
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Mortgage")
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(self.CATEGORIES)
        self.amount = money_spin()
        self.frequency = QComboBox()
        for label, months in (("Monthly", 1), ("Quarterly", 3), ("Every 6 months", 6), ("Yearly", 12)):
            self.frequency.addItem(label, months)
        self.next_due = date_edit()

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(7)
        form.addWidget(labelled("Name", self.name), 0, 0, 1, 2)
        form.addWidget(labelled("Category", self.category), 0, 2)
        form.addWidget(labelled("Amount", self.amount), 0, 3)
        form.addWidget(labelled("Periodicity", self.frequency), 1, 0, 1, 2)
        form.addWidget(labelled("Next due", self.next_due), 1, 2, 1, 2)
        self.body.addLayout(form)
        controls, save, clear, delete = button_row("Save recurring")
        self.save_button = save
        self.delete_button = delete
        self.editor_status = add_editor_status(
            controls,
            self.name,
            self.category,
            self.amount,
            self.frequency,
            self.next_due,
        )
        save.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        delete.clicked.connect(self.delete)
        self.body.addWidget(controls)
        self.table = standard_table(
            ["On", "Name", "Category", "Amount", "Period", "Next due"],
            145,
            "No recurring outgoings yet · add a mortgage, bill or subscription above",
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellClicked.connect(self.load_row)
        self.table.itemChanged.connect(self.toggle_enabled)
        self.body.addWidget(self.table)
        set_editor_mode(self.save_button, self.delete_button, False, "recurring")
        self.reload()

    def save(self) -> None:
        if not self.name.text().strip() or self.amount.value() <= 0:
            QMessageBox.information(self, "Expense details needed", "Enter a name and amount.")
            return
        item = RecurringExpense(
            self.selected_id,
            self.name.text().strip(),
            self.category.currentText().strip(),
            self.amount.value(),
            int(self.frequency.currentData()),
            qdate_to_date(self.next_due.date()),
            self.items[self.selected_id].enabled if self.selected_id in self.items else True,
        )
        self.database.save_recurring_expense(item)
        self.clear()
        self.reload()
        self.editor_status.mark_saved("Recurring payment saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.name.clear()
        self.category.setCurrentIndex(0)
        self.amount.setValue(0)
        self.frequency.setCurrentIndex(0)
        self.next_due.setDate(QDate.currentDate())
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "recurring")
        self.editor_status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if QMessageBox.question(self, "Delete expense", "Delete the selected recurring expense?") == QMessageBox.StandardButton.Yes:
            self.database.delete("recurring_expenses", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        rows = self.database.recurring_expenses()
        self.items = {item.id: item for item in rows if item.id is not None}
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            period = "Monthly" if item.frequency_months == 1 else f"Every {item.frequency_months} months"
            values = (item.name, item.category, money(item.amount), period, item.next_due.strftime("%d %b %Y"))
            self.table.setItem(row, 0, checkable_item(item.enabled, item.id))
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column + 1,
                    table_item(value, right_aligned=column == 2),
                )
            set_row_muted(self.table, row, not item.enabled)
        self.table.blockSignals(False)

    def toggle_enabled(self, table_item) -> None:
        if table_item.column() != 0:
            return
        item = self.items.get(table_item.data(Qt.ItemDataRole.UserRole))
        if not item:
            return
        enabled = table_item.checkState() == Qt.CheckState.Checked
        if item.enabled != enabled:
            item.enabled = enabled
            self.database.save_recurring_expense(item)
            set_row_muted(self.table, table_item.row(), not enabled)
            self.changed.emit()

    def load_row(self, row: int, column: int) -> None:
        item_id = self.table.item(row, 0).data(256)
        item = self.items.get(item_id)
        if not item:
            return
        self.selected_id = item.id
        self.name.setText(item.name)
        self.category.setCurrentText(item.category)
        self.amount.setValue(item.amount)
        index = self.frequency.findData(item.frequency_months)
        if index >= 0:
            self.frequency.setCurrentIndex(index)
        _set_date(self.next_due, item.next_due)
        set_editor_mode(self.save_button, self.delete_button, True, "recurring")
        self.editor_status.mark_editing()


class OneOffExpensePanel(Card):
    changed = Signal()
    CATEGORIES = ("Car", "Holiday", "Home", "Tax", "Health", "Gift", "Other")

    def __init__(self, database: Database) -> None:
        super().__init__("One-off payments", "Add larger expenses you know are coming up.")
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, OneOffExpense] = {}
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Summer holiday")
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(self.CATEGORIES)
        self.amount = money_spin()
        self.due_date = date_edit()

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Name", self.name), 0, 0)
        form.addWidget(labelled("Category", self.category), 0, 1)
        form.addWidget(labelled("Amount", self.amount), 0, 2)
        form.addWidget(labelled("Due date", self.due_date), 0, 3)
        self.body.addLayout(form)
        controls, save, clear, delete = button_row("Save one-off")
        self.save_button = save
        self.delete_button = delete
        self.editor_status = add_editor_status(
            controls, self.name, self.category, self.amount, self.due_date
        )
        save.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        delete.clicked.connect(self.delete)
        self.body.addWidget(controls)
        self.table = standard_table(
            ["On", "Name", "Category", "Amount", "Due date"],
            145,
            "No one-off payments planned · add a future purchase or event above",
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellClicked.connect(self.load_row)
        self.table.itemChanged.connect(self.toggle_enabled)
        self.body.addWidget(self.table)
        set_editor_mode(self.save_button, self.delete_button, False, "one-off")
        self.reload()

    def save(self) -> None:
        if not self.name.text().strip() or self.amount.value() <= 0:
            QMessageBox.information(self, "Payment details needed", "Enter a name and amount.")
            return
        item = OneOffExpense(
            self.selected_id,
            self.name.text().strip(),
            self.category.currentText().strip(),
            self.amount.value(),
            qdate_to_date(self.due_date.date()),
            self.items[self.selected_id].enabled if self.selected_id in self.items else True,
        )
        self.database.save_one_off_expense(item)
        self.clear()
        self.reload()
        self.editor_status.mark_saved("One-off payment saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.name.clear()
        self.category.setCurrentIndex(0)
        self.amount.setValue(0)
        self.due_date.setDate(QDate.currentDate())
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "one-off")
        self.editor_status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if QMessageBox.question(self, "Delete payment", "Delete the selected one-off payment?") == QMessageBox.StandardButton.Yes:
            self.database.delete("one_off_expenses", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        rows = self.database.one_off_expenses()
        self.items = {item.id: item for item in rows if item.id is not None}
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = (item.name, item.category, money(item.amount), item.due_date.strftime("%d %b %Y"))
            self.table.setItem(row, 0, checkable_item(item.enabled, item.id))
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column + 1,
                    table_item(value, right_aligned=column == 2),
                )
            set_row_muted(self.table, row, not item.enabled)
        self.table.blockSignals(False)

    def toggle_enabled(self, table_item) -> None:
        if table_item.column() != 0:
            return
        item = self.items.get(table_item.data(Qt.ItemDataRole.UserRole))
        if not item:
            return
        enabled = table_item.checkState() == Qt.CheckState.Checked
        if item.enabled != enabled:
            item.enabled = enabled
            self.database.save_one_off_expense(item)
            set_row_muted(self.table, table_item.row(), not enabled)
            self.changed.emit()

    def load_row(self, row: int, column: int) -> None:
        item_id = self.table.item(row, 0).data(256)
        item = self.items.get(item_id)
        if not item:
            return
        self.selected_id = item.id
        self.name.setText(item.name)
        self.category.setCurrentText(item.category)
        self.amount.setValue(item.amount)
        _set_date(self.due_date, item.due_date)
        set_editor_mode(self.save_button, self.delete_button, True, "one-off")
        self.editor_status.mark_editing()
        _set_date(self.due_date, item.due_date)
