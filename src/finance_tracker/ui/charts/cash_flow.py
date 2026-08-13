from __future__ import annotations

from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from ...forecast import add_months
from ...models import ForecastEvent
from ...monte_carlo import MonteCarloResult


class CashFlowChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(285)
        self.setMouseTracking(True)
        self._events: list[ForecastEvent] = []
        self._start = date.today()
        self._end = add_months(self._start, 12)
        self._points: list[tuple[QPointF, ForecastEvent]] = []
        self._percentile_points: list[tuple[QPointF, int]] = []
        self._simulation: MonteCarloResult | None = None
        self._opening_balance = 0.0

    def set_forecast(
        self,
        events: list[ForecastEvent],
        start: date,
        end: date,
        opening_balance: float = 0.0,
    ) -> None:
        self._events = events
        self._start = start
        self._end = end
        self._opening_balance = opening_balance
        self._simulation = None
        self._percentile_points = []
        self.update()

    def set_monte_carlo(
        self,
        events: list[ForecastEvent],
        result: MonteCarloResult,
        start: date,
        end: date,
        opening_balance: float = 0.0,
    ) -> None:
        self._events = events
        self._simulation = result
        self._start = start
        self._end = end
        self._opening_balance = opening_balance
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#111C2A"))

        plot_top = 34 if self._simulation else 18
        plot = QRectF(
            72,
            plot_top,
            max(1, self.width() - 94),
            max(1, self.height() - plot_top - 44),
        )
        if not self._events and not self._simulation and self._opening_balance == 0:
            painter.setPen(QColor("#8EA1B5"))
            font = painter.font()
            font.setPointSize(11)
            painter.setFont(font)
            painter.drawText(
                plot,
                Qt.AlignmentFlag.AlignCenter,
                "Add a monthly income plan or an expense to create your forecast",
            )
            return

        values = [0.0, self._opening_balance, *(item.cumulative for item in self._events)]
        if self._simulation:
            values.extend(self._simulation.p10)
            values.extend(self._simulation.p90)
        low, high = min(values), max(values)
        span = max(500.0, high - low)
        low -= span * 0.1
        high += span * 0.1
        if low > 0:
            low = 0.0
        if high < 0:
            high = 0.0

        def x_for(day: date) -> float:
            duration = max(1, (self._end - self._start).days)
            return plot.left() + (day - self._start).days / duration * plot.width()

        def y_for(value: float) -> float:
            return plot.bottom() - (value - low) / (high - low) * plot.height()

        grid_pen = QPen(QColor("#26384A"), 1)
        label_pen = QPen(QColor("#8497AA"), 1)
        small_font = QFont(painter.font())
        small_font.setPointSize(8)
        painter.setFont(small_font)
        for index in range(5):
            value = low + (high - low) * index / 4
            y = y_for(value)
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(label_pen)
            painter.drawText(
                QRectF(0, y - 9, plot.left() - 9, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                self._compact_money(value),
            )

        month = self._start.replace(day=1)
        tick_index = 0
        while month < self._end:
            if month >= self._start and tick_index % (2 if (self._end - self._start).days > 430 else 1) == 0:
                x = x_for(month)
                painter.setPen(QPen(QColor("#1C2B3B"), 1))
                painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
                painter.setPen(label_pen)
                painter.drawText(
                    QRectF(x - 32, plot.bottom() + 8, 64, 20),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    month.strftime("%b %y"),
                )
            month = add_months(month, 1)
            tick_index += 1

        zero_y = y_for(0.0)
        painter.setPen(QPen(QColor("#587087"), 1))
        painter.drawLine(QPointF(plot.left(), zero_y), QPointF(plot.right(), zero_y))

        if self._simulation:
            self._draw_simulation(painter, plot, x_for, y_for)

        path = QPainterPath(QPointF(plot.left(), y_for(self._opening_balance)))
        previous_value = self._opening_balance
        self._points = []
        for item in self._events:
            x = x_for(item.event_date)
            path.lineTo(x, y_for(previous_value))
            path.lineTo(x, y_for(item.cumulative))
            point = QPointF(x, y_for(item.cumulative))
            self._points.append((point, item))
            previous_value = item.cumulative
        path.lineTo(plot.right(), y_for(previous_value))

        baseline_pen = QPen(
            QColor("#D7E0E8") if self._simulation else QColor("#38D6C7"),
            1.4 if self._simulation else 2.4,
        )
        if self._simulation:
            baseline_pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(baseline_pen)
        painter.drawPath(path)
        for point, item in self._points:
            colour = QColor("#5DE3A1") if item.amount >= 0 else QColor("#FF7C83")
            painter.setPen(QPen(QColor("#111C2A"), 1.5))
            painter.setBrush(colour)
            radius = 3.0 if self._simulation else 4.5
            painter.drawEllipse(point, radius, radius)

    def _draw_simulation(self, painter, plot, x_for, y_for) -> None:
        result = self._simulation
        if not result:
            return

        def band_path(upper: list[float], lower: list[float]) -> QPainterPath:
            path = QPainterPath(
                QPointF(x_for(result.dates[0]), y_for(upper[0]))
            )
            for day, value in zip(result.dates[1:], upper[1:]):
                path.lineTo(x_for(day), y_for(value))
            for day, value in reversed(list(zip(result.dates, lower))):
                path.lineTo(x_for(day), y_for(value))
            path.closeSubpath()
            return path

        painter.setPen(Qt.PenStyle.NoPen)
        outer = QColor("#277A82")
        outer.setAlpha(80)
        painter.setBrush(outer)
        painter.drawPath(band_path(result.p90, result.p10))

        inner = QColor("#35BAAA")
        inner.setAlpha(105)
        painter.setBrush(inner)
        painter.drawPath(band_path(result.p75, result.p25))

        median_path = QPainterPath(
            QPointF(x_for(result.dates[0]), y_for(result.p50[0]))
        )
        self._percentile_points = []
        for index, (day, value) in enumerate(zip(result.dates, result.p50)):
            point = QPointF(x_for(day), y_for(value))
            if index:
                median_path.lineTo(point)
            self._percentile_points.append((point, index))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#5DE3A1"), 2.5))
        painter.drawPath(median_path)

        painter.setFont(QFont(painter.font().family(), 8))
        painter.setPen(QColor("#8EA1B5"))
        painter.drawText(
            QRectF(plot.left(), 4, plot.width(), 20),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            "10–90% range   25–75% range   Median   · · Baseline",
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._simulation and self._percentile_points:
            point, index = min(
                self._percentile_points,
                key=lambda value: abs(value[0].x() - event.position().x()),
            )
            if abs(point.x() - event.position().x()) < 24:
                result = self._simulation
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    (
                        f"{result.dates[index]:%b %Y}\n"
                        f"Median {self._compact_money(result.p50[index])}\n"
                        f"10–90% {self._compact_money(result.p10[index])} to "
                        f"{self._compact_money(result.p90[index])}"
                    ),
                    self,
                )
                return
        if not self._points:
            return
        nearest = min(
            self._points,
            key=lambda value: abs(value[0].x() - event.position().x())
            + abs(value[0].y() - event.position().y()) * 0.35,
        )
        point, item = nearest
        if (point - event.position()).manhattanLength() < 42:
            sign = "+" if item.amount >= 0 else "−"
            detail = f"\n{item.detail}" if item.detail else ""
            QToolTip.showText(
                event.globalPosition().toPoint(),
                (
                    f"{item.event_date:%d %b %Y} · {item.label}\n"
                    f"{sign}£{abs(item.amount):,.2f} · total £{item.cumulative:,.2f}{detail}"
                ),
                self,
            )
        else:
            QToolTip.hideText()

    @staticmethod
    def _compact_money(value: float) -> str:
        sign = "−" if value < 0 else ""
        amount = abs(value)
        if amount >= 1_000_000:
            return f"{sign}£{amount / 1_000_000:.1f}m"
        if amount >= 1_000:
            return f"{sign}£{amount / 1_000:.0f}k"
        return f"{sign}£{amount:.0f}"
