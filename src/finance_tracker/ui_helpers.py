from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)


class Card(QFrame):
    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("role", "card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(10)
        heading = QLabel(title)
        heading.setProperty("role", "cardTitle")
        self.body.addWidget(heading)
        if subtitle:
            description = QLabel(subtitle)
            description.setProperty("role", "muted")
            description.setWordWrap(True)
            self.body.addWidget(description)


class SummaryPill(QFrame):
    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "summary")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 9, 14, 9)
        layout.setSpacing(1)
        self.title = QLabel(title.upper())
        self.title.setProperty("role", "summaryTitle")
        self.value = QLabel("£0")
        self.value.setProperty("role", "summaryValue")
        layout.addWidget(self.title)
        layout.addWidget(self.value)


def money_spin(maximum: float = 10_000_000.0) -> QDoubleSpinBox:
    widget = QDoubleSpinBox()
    widget.setRange(0.0, maximum)
    widget.setDecimals(2)
    widget.setPrefix("£ ")
    widget.setGroupSeparatorShown(True)
    widget.setSingleStep(100.0)
    return widget


def number_spin(maximum: float = 1_000_000.0, decimals: int = 3) -> QDoubleSpinBox:
    widget = QDoubleSpinBox()
    widget.setRange(0.0, maximum)
    widget.setDecimals(decimals)
    widget.setGroupSeparatorShown(True)
    return widget


def percent_spin() -> QDoubleSpinBox:
    widget = QDoubleSpinBox()
    widget.setRange(0.0, 100.0)
    widget.setDecimals(2)
    widget.setSuffix(" %")
    widget.setSingleStep(0.5)
    return widget


def signed_percent_spin() -> QDoubleSpinBox:
    widget = QDoubleSpinBox()
    widget.setRange(-99.9, 1_000.0)
    widget.setDecimals(2)
    widget.setSuffix(" % / year")
    widget.setSingleStep(0.5)
    return widget


def volatility_spin() -> QDoubleSpinBox:
    widget = QDoubleSpinBox()
    widget.setRange(0.0, 300.0)
    widget.setDecimals(2)
    widget.setSuffix(" % / year")
    widget.setSingleStep(1.0)
    return widget


def month_edit(value: QDate | None = None) -> QDateEdit:
    widget = QDateEdit(value or QDate.currentDate())
    widget.setCalendarPopup(True)
    widget.setDisplayFormat("MMM yyyy")
    return widget


def date_edit(value: QDate | None = None) -> QDateEdit:
    widget = QDateEdit(value or QDate.currentDate())
    widget.setCalendarPopup(True)
    widget.setDisplayFormat("dd MMM yyyy")
    return widget


def standard_table(headers: list[str], minimum_height: int = 150) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setStretchLastSection(True)
    table.setMinimumHeight(minimum_height)
    table.setMaximumHeight(minimum_height + 65)
    return table


def button_row(save_text: str = "Save", delete_text: str = "Delete") -> tuple[QWidget, QPushButton, QPushButton, QPushButton]:
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(7)
    save = QPushButton(save_text)
    save.setProperty("role", "primary")
    clear = QPushButton("Clear")
    delete = QPushButton(delete_text)
    delete.setProperty("role", "danger")
    layout.addWidget(save)
    layout.addWidget(clear)
    layout.addStretch()
    layout.addWidget(delete)
    return container, save, clear, delete


def labelled(label: str, widget: QWidget) -> QWidget:
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    caption = QLabel(label)
    caption.setProperty("role", "fieldLabel")
    layout.addWidget(caption)
    layout.addWidget(widget)
    return container


def qdate_to_date(value: QDate):
    return value.toPython()


def money(value: float) -> str:
    sign = "−" if value < 0 else ""
    return f"{sign}£{abs(value):,.2f}"


def table_item(text: str, item_id: int | None = None):
    from PySide6.QtWidgets import QTableWidgetItem

    item = QTableWidgetItem(text)
    if item_id is not None:
        item.setData(Qt.ItemDataRole.UserRole, item_id)
    return item


def checkable_item(checked: bool, item_id: int):
    from PySide6.QtWidgets import QTableWidgetItem

    item = QTableWidgetItem()
    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
    item.setCheckState(
        Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
    )
    item.setData(Qt.ItemDataRole.UserRole, item_id)
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return item
