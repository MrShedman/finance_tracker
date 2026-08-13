from __future__ import annotations

from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from ...models import StockPrice


class StockHistoryChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(145)
        self.setMaximumHeight(180)
        self.setMouseTracking(True)
        self._history: list[StockPrice] = []
        self._points: list[tuple[QPointF, StockPrice]] = []

    def set_history(self, history: list[StockPrice]) -> None:
        self._history = history
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0D1825"))
        plot = QRectF(55, 13, max(1, self.width() - 70), max(1, self.height() - 39))
        if len(self._history) < 2:
            painter.setPen(QColor("#8EA1B5"))
            painter.drawText(
                plot,
                Qt.AlignmentFlag.AlignCenter,
                "Fetch market data to show GBP price history",
            )
            return

        low = min(point.gbp_close for point in self._history)
        high = max(point.gbp_close for point in self._history)
        span = max(high - low, max(high, 1.0) * 0.05)
        low -= span * 0.08
        high += span * 0.08
        first_date = self._history[0].price_date
        last_date = self._history[-1].price_date
        duration = max(1, (last_date - first_date).days)

        def chart_point(point: StockPrice) -> QPointF:
            x = plot.left() + (point.price_date - first_date).days / duration * plot.width()
            y = plot.bottom() - (point.gbp_close - low) / (high - low) * plot.height()
            return QPointF(x, y)

        label_pen = QPen(QColor("#8497AA"), 1)
        grid_pen = QPen(QColor("#26384A"), 1)
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        for index in range(3):
            value = low + (high - low) * index / 2
            y = plot.bottom() - index * plot.height() / 2
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(label_pen)
            painter.drawText(
                QRectF(0, y - 9, plot.left() - 7, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"£{value:,.2f}",
            )

        path = QPainterPath()
        self._points = []
        for index, history_point in enumerate(self._history):
            point = chart_point(history_point)
            if index:
                path.lineTo(point)
            else:
                path.moveTo(point)
            self._points.append((point, history_point))
        painter.setPen(QPen(QColor("#38D6C7"), 2))
        painter.drawPath(path)

        painter.setPen(label_pen)
        painter.drawText(
            QRectF(plot.left(), plot.bottom() + 5, 90, 18),
            Qt.AlignmentFlag.AlignLeft,
            first_date.strftime("%b %Y"),
        )
        painter.drawText(
            QRectF(plot.right() - 90, plot.bottom() + 5, 90, 18),
            Qt.AlignmentFlag.AlignRight,
            last_date.strftime("%b %Y"),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._points:
            return
        point, price = min(
            self._points,
            key=lambda value: abs(value[0].x() - event.position().x()),
        )
        if abs(point.x() - event.position().x()) < 18:
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{price.price_date:%d %b %Y}\n£{price.gbp_close:,.2f}",
                self,
            )
        else:
            QToolTip.hideText()
