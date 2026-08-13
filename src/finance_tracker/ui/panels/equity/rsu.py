from __future__ import annotations

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ....database import Database
from ....forecast import projected_stock_price
from ....models import RsuVest
from ...widgets import (
    add_editor_status,
    button_row,
    date_edit,
    labelled,
    money,
    number_spin,
    qdate_to_date,
    set_editor_mode,
    standard_table,
    table_item,
)
from .common import set_date


class RsuSection(QWidget):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, RsuVest] = {}
        self.owner = QComboBox()
        self.vest_date = date_edit()
        self.shares = number_spin()
        self.note = QLineEdit()
        self.note.setPlaceholderText("Optional note")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        title = QLabel("RSU VEST")
        title.setProperty("role", "fieldLabel")
        layout.addWidget(title)
        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Employee", self.owner), 0, 0)
        form.addWidget(labelled("Vest date", self.vest_date), 0, 1)
        form.addWidget(labelled("Shares", self.shares), 0, 2)
        form.addWidget(labelled("Note", self.note), 0, 3)
        layout.addLayout(form)

        controls, self.save_button, clear, self.delete_button = button_row(
            "Save RSU vest"
        )
        self.status = add_editor_status(
            controls, self.owner, self.vest_date, self.shares, self.note
        )
        layout.addWidget(controls)
        self.table = standard_table(
            ["Person", "Vest", "Shares", "Est. price", "Est. gross"],
            105,
            "No RSU vests added · enter the first vest above",
        )
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        layout.addWidget(self.table)

        self.save_button.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        self.delete_button.clicked.connect(self.delete)
        self.table.cellClicked.connect(self.load_row)
        set_editor_mode(self.save_button, self.delete_button, False, "RSU vest")
        self.reload_people()
        self.reload()

    def reload_people(self) -> None:
        selected = self.owner.currentData() if self.owner.count() else None
        self.owner.blockSignals(True)
        self.owner.clear()
        for person in self.database.people():
            self.owner.addItem(person.name, person.id)
        self.owner.setCurrentIndex(max(0, self.owner.findData(selected)))
        self.owner.blockSignals(False)

    def save(self) -> None:
        if self.shares.value() <= 0:
            QMessageBox.information(
                self, "Vest details needed", "Enter the number of shares vesting."
            )
            return
        self.database.save_rsu_vest(
            RsuVest(
                id=self.selected_id,
                person_id=int(self.owner.currentData()),
                vest_date=qdate_to_date(self.vest_date.date()),
                shares=self.shares.value(),
                note=self.note.text().strip(),
            )
        )
        self.clear()
        self.reload()
        self.status.mark_saved("RSU vest saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.vest_date.setDate(QDate.currentDate())
        self.shares.setValue(0)
        self.note.clear()
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "RSU vest")
        self.status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if (
            QMessageBox.question(
                self, "Delete RSU vest", "Delete the selected vest?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.database.delete("rsu_vests", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        people = {person.id: person for person in self.database.people()}
        stock = self.database.stock_assumption()
        vests = self.database.rsu_vests()
        self.items = {item.id: item for item in vests if item.id is not None}
        self.table.setRowCount(len(vests))
        for row, item in enumerate(vests):
            price = projected_stock_price(stock, item.vest_date)
            values = (
                people[item.person_id].name,
                item.vest_date.strftime("%d %b %Y"),
                f"{item.shares:g}",
                money(price),
                money(item.shares * price),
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
        self.owner.setCurrentIndex(self.owner.findData(item.person_id))
        set_date(self.vest_date, item.vest_date)
        self.shares.setValue(item.shares)
        self.note.setText(item.note)
        set_editor_mode(self.save_button, self.delete_button, True, "RSU vest")
        self.status.mark_editing()
