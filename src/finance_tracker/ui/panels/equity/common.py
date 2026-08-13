from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate


def set_date(widget, value: date) -> None:
    widget.setDate(QDate(value.year, value.month, value.day))


def next_purchase_date(today: date) -> date:
    candidates = (
        date(today.year, 1, 31),
        date(today.year, 7, 31),
        date(today.year + 1, 1, 31),
    )
    return next(candidate for candidate in candidates if candidate >= today)
