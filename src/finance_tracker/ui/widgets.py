from __future__ import annotations

from PySide6.QtCore import QDate, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
        self.body.setContentsMargins(18, 17, 18, 18)
        self.body.setSpacing(12)
        heading_group = QWidget()
        heading_layout = QVBoxLayout(heading_group)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(3)
        heading = QLabel(title)
        heading.setProperty("role", "cardTitle")
        heading_layout.addWidget(heading)
        if subtitle:
            description = QLabel(subtitle)
            description.setProperty("role", "muted")
            description.setWordWrap(True)
            heading_layout.addWidget(description)
        self.body.addWidget(heading_group)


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


class ProgressButton(QPushButton):
    """A compact action button whose background shows task completion."""

    def __init__(
        self,
        text: str,
        parent: QWidget | None = None,
        *,
        running_text: str = "Running",
        accessible_task: str = "Monte Carlo simulation",
        minimum_width: int = 176,
    ) -> None:
        super().__init__(text, parent)
        self._idle_text = text
        self._running_text = running_text
        self._accessible_task = accessible_task
        self._progress = 0
        self._running = False
        self._stopping = False
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(minimum_width)
        self.setMinimumHeight(38)

    @property
    def progress(self) -> int:
        return self._progress

    def start(self) -> None:
        self._progress = 0
        self._running = True
        self._stopping = False
        self.setAccessibleName(f"{self._accessible_task} running, 0 percent")
        self.setEnabled(False)
        self.update()

    def set_progress(self, value: int) -> None:
        self._progress = max(0, min(100, int(value)))
        self.setAccessibleName(
            f"{self._accessible_task} running, {self._progress} percent"
        )
        self.update()

    def set_stopping(self) -> None:
        if self._running:
            self._stopping = True
            self.setAccessibleName(f"{self._accessible_task} stopping")
            self.update()

    def reset(self) -> None:
        self._progress = 0
        self._running = False
        self._stopping = False
        self.setAccessibleName(self._idle_text)
        self.setEnabled(True)
        self.update()

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(max(self.minimumWidth(), hint.width()), max(38, hint.height()))

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(rect, 7, 7)

        if self._running:
            painter.fillPath(shape, QColor("#172A36"))
            if self._progress:
                painter.save()
                painter.setClipPath(shape)
                fill = QRectF(
                    rect.left(),
                    rect.top(),
                    rect.width() * self._progress / 100,
                    rect.height(),
                )
                painter.fillRect(fill, QColor("#248F8A"))
                painter.restore()
            border = QColor("#38D6C7")
            text = (
                "Stopping…"
                if self._stopping
                else f"{self._running_text} · {self._progress}%"
            )
            text_colour = QColor("#F4FFFD")
        else:
            base = QColor("#3DCEC0" if self.underMouse() else "#28B8AB")
            painter.fillPath(shape, base)
            border = base
            text = self._idle_text
            text_colour = QColor("#071412")

        painter.setPen(QPen(border, 1))
        painter.drawPath(shape)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(text_colour)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        if self.hasFocus() and not self._running:
            focus = rect.adjusted(3, 3, -3, -3)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#E8FFFC"), 1, Qt.PenStyle.DotLine))
            painter.drawRoundedRect(focus, 4, 4)


class EditorStatus(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "editorStatus")
        self._watched_widgets: list[QWidget] = []

    def watch(self, *widgets: QWidget) -> None:
        for widget in widgets:
            self._watched_widgets.append(widget)
            if isinstance(widget, QLineEdit):
                widget.textEdited.connect(self.mark_dirty)
            elif isinstance(widget, QComboBox):
                widget.activated.connect(self.mark_dirty)
            elif isinstance(widget, QCheckBox):
                widget.clicked.connect(self.mark_dirty)
            elif isinstance(widget, QDateEdit):
                widget.dateChanged.connect(self.mark_dirty)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.valueChanged.connect(self.mark_dirty)

    def mark_dirty(self, *args) -> None:
        self._set_status("● Unsaved changes", "dirty")

    def mark_switch_blocked(self) -> None:
        self._set_status("● Save or clear changes before switching rows", "dirty")

    def mark_saved(self, message: str = "Saved") -> None:
        self._set_status(f"✓ {message}", "saved")

    def mark_editing(self) -> None:
        self._set_status("Editing selected row", "editing")

    def mark_clean(self) -> None:
        self._set_status("", "clean")

    @property
    def is_dirty(self) -> bool:
        return self.property("state") == "dirty"

    @property
    def editor_widgets(self) -> tuple[QWidget, ...]:
        controls = self.parentWidget()
        return (
            *self._watched_widgets,
            *((controls,) if controls is not None else ()),
        )

    def _set_status(self, text: str, state: str) -> None:
        self.setText(text)
        self.setProperty("state", state)
        self.style().unpolish(self)
        self.style().polish(self)


class PolishedTable(QTableWidget):
    def __init__(self, rows: int, columns: int) -> None:
        super().__init__(rows, columns)
        self.empty_text = ""
        self._hovered_row = -1
        self._show_edit_indicator = True
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def set_empty_text(self, text: str) -> None:
        self.empty_text = text
        self.viewport().update()

    def set_edit_indicator(self, visible: bool) -> None:
        self._show_edit_indicator = visible
        self.viewport().update()

    def paintEvent(self, event: object) -> None:
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        if self.rowCount() == 0 and self.empty_text:
            painter.setPen(QColor("#71869A"))
            font = painter.font()
            font.setItalic(True)
            painter.setFont(font)
            painter.drawText(
                self.viewport().rect().adjusted(18, 18, -18, -18),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.empty_text,
            )
        elif self._show_edit_indicator and 0 <= self._hovered_row < self.rowCount():
            item = self.item(self._hovered_row, self.columnCount() - 1)
            if item:
                rect = self.visualItemRect(item)
                painter.setPen(QColor("#9DB0C1"))
                painter.drawText(
                    rect.adjusted(0, 0, -7, 0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    "✎",
                )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        index = self.indexAt(event.position().toPoint())
        row = index.row() if index.isValid() else -1
        if row != self._hovered_row:
            self._hovered_row = row
            self.viewport().update()
        self.viewport().setCursor(
            Qt.CursorShape.PointingHandCursor
            if row >= 0 and self._show_edit_indicator
            else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._hovered_row = -1
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self.viewport().update()
        super().leaveEvent(event)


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


def standard_table(
    headers: list[str],
    minimum_height: int = 150,
    empty_text: str = "",
) -> PolishedTable:
    table = PolishedTable(0, len(headers))
    table.set_empty_text(empty_text)
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(30)
    table.horizontalHeader().setMinimumHeight(32)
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


def add_editor_status(container: QWidget, *fields: QWidget) -> EditorStatus:
    status = EditorStatus()
    status.watch(*fields)
    container.layout().insertWidget(2, status, 1)
    return status


def set_editor_mode(
    save: QPushButton,
    delete: QPushButton,
    editing: bool,
    noun: str,
) -> None:
    save.setText(f"Update {noun}" if editing else f"Save {noun}")
    delete.setEnabled(editing)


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


def table_item(
    text: str,
    item_id: int | None = None,
    *,
    right_aligned: bool = False,
    muted: bool = False,
):
    from PySide6.QtWidgets import QTableWidgetItem

    item = QTableWidgetItem(text)
    if item_id is not None:
        item.setData(Qt.ItemDataRole.UserRole, item_id)
    if right_aligned:
        item.setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
    if muted:
        item.setForeground(QColor("#64798C"))
    return item


def set_row_muted(table: QTableWidget, row: int, muted: bool) -> None:
    for column in range(table.columnCount()):
        item = table.item(row, column)
        if item:
            item.setForeground(QColor("#64798C") if muted else QColor("#E8EFF7"))


def signed_money(value: float) -> str:
    if value > 0:
        return f"+£{value:,.2f}"
    return money(value)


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
