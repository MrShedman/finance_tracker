from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ....database import Database
from ....forecast import offering_start_for_purchase, projected_stock_price
from ....models import EsppOffering
from ...widgets import (
    add_editor_status,
    button_row,
    date_edit,
    labelled,
    money,
    money_spin,
    qdate_to_date,
    set_editor_mode,
    standard_table,
    table_item,
)
from .common import next_purchase_date, set_date


class EsppSection(QWidget):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, EsppOffering] = {}
        self.owner = QComboBox()
        self.opening_pot = money_spin()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        owner_row = QHBoxLayout()
        owner_row.addWidget(labelled("Employee", self.owner))
        owner_row.addWidget(labelled("ESPP pot at forecast start", self.opening_pot))
        owner_row.addStretch()
        layout.addLayout(owner_row)

        title = QLabel("ESPP PURCHASE")
        title.setProperty("role", "fieldLabel")
        layout.addWidget(title)
        purchase = next_purchase_date(date.today())
        self.start_date = date_edit()
        set_date(self.start_date, offering_start_for_purchase(purchase))
        self.purchase_date = date_edit()
        set_date(self.purchase_date, purchase)
        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Offering starts", self.start_date), 0, 0)
        form.addWidget(labelled("Purchase date", self.purchase_date), 0, 1)
        layout.addLayout(form)

        controls, self.save_button, clear, self.delete_button = button_row(
            "Save ESPP purchase"
        )
        self.status = add_editor_status(
            controls, self.owner, self.start_date, self.purchase_date
        )
        layout.addWidget(controls)
        self.table = standard_table(
            [
                "Person",
                "Offering start",
                "Purchase",
                "Est. start",
                "Est. end",
                "Buy at",
            ],
            105,
            "No ESPP purchases planned · add the next offering above",
        )
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        layout.addWidget(self.table)

        self.owner.currentIndexChanged.connect(self.load_opening_pot)
        self.opening_pot.editingFinished.connect(self.save_opening_pot)
        self.purchase_date.dateChanged.connect(self.infer_offering_start)
        self.save_button.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        self.delete_button.clicked.connect(self.delete)
        self.table.cellClicked.connect(self.load_row)
        set_editor_mode(self.save_button, self.delete_button, False, "ESPP purchase")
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
        self.load_opening_pot()

    def infer_offering_start(self, value: QDate) -> None:
        set_date(self.start_date, offering_start_for_purchase(value.toPython()))

    def load_opening_pot(self) -> None:
        person_id = self.owner.currentData()
        if person_id is not None:
            self.opening_pot.setValue(
                float(
                    self.database.get_setting(
                        f"opening_espp_pot_{person_id}", "0"
                    )
                )
            )

    def save_opening_pot(self) -> None:
        person_id = self.owner.currentData()
        if person_id is not None:
            self.database.set_setting(
                f"opening_espp_pot_{person_id}", self.opening_pot.value()
            )
            self.changed.emit()

    def opening_pots(self) -> dict[int, float]:
        return {
            person.id: float(
                self.database.get_setting(f"opening_espp_pot_{person.id}", "0")
            )
            for person in self.database.people()
            if person.id is not None
        }

    def save(self) -> None:
        self.database.save_espp_offering(
            EsppOffering(
                id=self.selected_id,
                person_id=int(self.owner.currentData()),
                offering_start_date=qdate_to_date(self.start_date.date()),
                purchase_date=qdate_to_date(self.purchase_date.date()),
            )
        )
        self.clear()
        self.reload()
        self.status.mark_saved("ESPP purchase saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        purchase = next_purchase_date(date.today())
        set_date(self.purchase_date, purchase)
        set_date(self.start_date, offering_start_for_purchase(purchase))
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "ESPP purchase")
        self.status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if (
            QMessageBox.question(
                self, "Delete ESPP purchase", "Delete the selected purchase?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.database.delete("espp_offerings", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        people = {person.id: person for person in self.database.people()}
        stock = self.database.stock_assumption()
        offerings = self.database.espp_offerings()
        self.items = {item.id: item for item in offerings if item.id is not None}
        self.table.setRowCount(len(offerings))
        for row, item in enumerate(offerings):
            start_price = projected_stock_price(stock, item.offering_start_date)
            end_price = projected_stock_price(stock, item.purchase_date)
            values = (
                people[item.person_id].name,
                item.offering_start_date.strftime("%d %b %Y"),
                item.purchase_date.strftime("%d %b %Y"),
                money(start_price),
                money(end_price),
                (
                    money(min(start_price, end_price) * 0.85)
                    if start_price and end_price
                    else "—"
                ),
            )
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column,
                    table_item(
                        value,
                        item.id if column == 0 else None,
                        right_aligned=column >= 3,
                    ),
                )

    def load_row(self, row: int, column: int) -> None:
        item = self.items.get(self.table.item(row, 0).data(256))
        if not item:
            return
        self.selected_id = item.id
        self.owner.setCurrentIndex(self.owner.findData(item.person_id))
        set_date(self.start_date, item.offering_start_date)
        set_date(self.purchase_date, item.purchase_date)
        set_editor_mode(self.save_button, self.delete_button, True, "ESPP purchase")
        self.status.mark_editing()
