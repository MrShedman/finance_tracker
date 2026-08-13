from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
)

from ..forecast import (
    ForecastInputs,
    first_negative_date,
    lowest_cash_point,
    monthly_forecast_rows,
)
from ..models import ForecastEvent
from ..monte_carlo import MonteCarloResult
from .charts import CashFlowChart
from .widgets import (
    Card,
    ProgressButton,
    SummaryPill,
    labelled,
    money,
    signed_money,
    standard_table,
    table_item,
)


class ForecastView(Card):
    """Renders deterministic and simulated household cash forecasts."""

    def __init__(self) -> None:
        super().__init__(
            "Household cash forecast",
            "Opening cash plus net payslips, equity and expected payments. "
            "Hover over the chart or inspect each monthly period.",
        )
        summaries = QHBoxLayout()
        summaries.setSpacing(9)
        self.opening_summary = SummaryPill("Opening cash")
        self.closing_summary = SummaryPill("Closing cash")
        self.runway_summary = SummaryPill("Cash runway")
        self.pay_summary = SummaryPill("Household pay")
        self.equity_summary = SummaryPill("Equity events")
        self.expense_summary = SummaryPill("Outgoings")
        for summary in (
            self.opening_summary,
            self.closing_summary,
            self.runway_summary,
            self.pay_summary,
            self.equity_summary,
            self.expense_summary,
        ):
            summaries.addWidget(summary, 1)
        self.body.addLayout(summaries)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_label = QLabel("FORECAST VIEW")
        mode_label.setProperty("role", "fieldLabel")
        mode_row.addWidget(mode_label)
        self.baseline_button = QPushButton("Baseline")
        self.baseline_button.setProperty("role", "mode")
        self.simulation_button = QPushButton("Simulation")
        self.simulation_button.setProperty("role", "mode")
        self.simulation_button.setEnabled(False)
        mode_row.addWidget(self.baseline_button)
        mode_row.addWidget(self.simulation_button)
        mode_row.addStretch()
        self.body.addLayout(mode_row)

        simulation_bar = QFrame()
        simulation_bar.setProperty("role", "controlBar")
        controls = QHBoxLayout(simulation_bar)
        controls.setContentsMargins(12, 9, 10, 9)
        controls.setSpacing(10)
        copy = QVBoxLayout()
        copy.setSpacing(1)
        title = QLabel("STOCK UNCERTAINTY")
        title.setProperty("role", "fieldLabel")
        copy.addWidget(title)
        self.simulation_status = QLabel()
        self.simulation_status.setProperty("role", "muted")
        self.simulation_status.setWordWrap(True)
        copy.addWidget(self.simulation_status)
        controls.addLayout(copy, 1)
        self.simulation_count = QComboBox()
        for value in (1_000, 2_500, 5_000):
            self.simulation_count.addItem(f"{value:,}", value)
        self.simulation_count.setCurrentIndex(1)
        controls.addWidget(labelled("Paths", self.simulation_count))
        self.run_simulation_button = ProgressButton("Run Monte Carlo")
        controls.addWidget(
            self.run_simulation_button, alignment=Qt.AlignmentFlag.AlignBottom
        )
        self.body.addWidget(simulation_bar)

        visuals = QSplitter(Qt.Orientation.Horizontal)
        visuals.setChildrenCollapsible(False)
        visuals.setHandleWidth(8)
        self.chart = CashFlowChart()
        visuals.addWidget(self.chart)
        self.monthly_table = standard_table(
            ["Month", "Pay", "Equity", "Spend", "Net", "Closing"], 285
        )
        self.monthly_table.set_edit_indicator(False)
        self.monthly_table.setMinimumWidth(470)
        self.monthly_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        header = self.monthly_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(70)
        for column in (0, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.monthly_table.verticalHeader().setDefaultSectionSize(27)
        visuals.addWidget(self.monthly_table)
        visuals.setStretchFactor(0, 3)
        visuals.setStretchFactor(1, 2)
        visuals.setSizes([780, 500])
        self.body.addWidget(visuals)

    def set_mode(self, mode: str) -> None:
        for button, active in (
            (self.baseline_button, mode == "baseline"),
            (self.simulation_button, mode == "simulation"),
        ):
            button.setProperty("active", "true" if active else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def show_baseline(
        self,
        events: list[ForecastEvent],
        inputs: ForecastInputs,
        start: date,
        end: date,
        months: int,
        *,
        full_summary: bool = False,
    ) -> None:
        self.chart.set_forecast(events, start, end, inputs.opening_balance)
        self._write_monthly_rows(
            monthly_forecast_rows(events, start, months, inputs.opening_balance)
        )
        closing = events[-1].cumulative if events else inputs.opening_balance
        shortfall = start if inputs.opening_balance < 0 else first_negative_date(events)
        self.closing_summary.title.setText("CLOSING CASH")
        self.closing_summary.value.setText(money(closing))
        self.closing_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if closing >= 0 else '#FF7C83'};"
        )
        self.runway_summary.title.setText("CASH RUNWAY")
        self.runway_summary.value.setText(
            shortfall.strftime("%d %b %y") if shortfall else f"{months}+ months"
        )
        self.runway_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if shortfall is None else '#FF7C83'};"
        )
        if full_summary:
            self._show_full_summary(events, inputs, start, months)
        self.set_mode("baseline")

    def _show_full_summary(
        self,
        events: list[ForecastEvent],
        inputs: ForecastInputs,
        start: date,
        months: int,
    ) -> None:
        pay = sum(item.amount for item in events if item.category == "Income")
        equity = sum(item.amount for item in events if item.category == "Equity")
        outgoings = -sum(
            item.amount
            for item in events
            if item.amount < 0 and item.category not in {"Income", "Equity"}
        )
        lowest_cash, lowest_date = lowest_cash_point(events, inputs.opening_balance)
        self.opening_summary.value.setText(money(inputs.opening_balance))
        self.runway_summary.setToolTip(
            f"Lowest forecast cash: {money(lowest_cash)}"
            + (f" on {lowest_date:%d %b %Y}" if lowest_date else " at the start")
        )
        self.pay_summary.value.setText(money(pay))
        self.equity_summary.value.setText(money(equity))
        self.expense_summary.value.setText(money(outgoings))

    def show_simulation(
        self,
        events: list[ForecastEvent],
        result: MonteCarloResult,
        inputs: ForecastInputs,
        start: date,
        end: date,
        months: int,
    ) -> None:
        self.chart.set_monte_carlo(
            events, result, start, end, inputs.opening_balance
        )
        rows = monthly_forecast_rows(events, start, months, inputs.opening_balance)
        for index, row in enumerate(rows):
            median_change = result.p50[index + 1] - result.p50[index]
            row.equity = median_change - row.income + row.spending
            row.net_change = median_change
            row.closing_balance = result.p50[index + 1]
        self._write_monthly_rows(rows, monte_carlo=True)
        self.closing_summary.title.setText("MEDIAN CLOSING")
        self.closing_summary.value.setText(money(result.terminal_median))
        self.closing_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if result.terminal_median >= 0 else '#FF7C83'};"
        )
        self.runway_summary.title.setText("SHORTFALL RISK")
        self.runway_summary.value.setText(
            f"{result.probability_cash_shortfall:.1f}%"
        )
        self.runway_summary.value.setStyleSheet(
            "color: "
            f"{'#5DE3A1' if result.probability_cash_shortfall == 0 else '#FFB86B'};"
        )
        self.set_mode("simulation")

    def _write_monthly_rows(self, rows, monte_carlo: bool = False) -> None:
        self.monthly_table.setToolTip(
            "Monte Carlo median by period"
            if monte_carlo
            else "Deterministic baseline by period"
        )
        self.monthly_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = (
                row.period_start.strftime("%b %Y"),
                money(row.income),
                money(row.equity),
                money(row.spending),
                signed_money(row.net_change),
                money(row.closing_balance),
            )
            for column, value in enumerate(values):
                item = table_item(value)
                if column:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if column == 4:
                    item.setForeground(
                        QColor("#5DE3A1" if row.net_change >= 0 else "#FF7C83")
                    )
                if column == 5 and row.closing_balance < 0:
                    item.setForeground(QColor("#FF7C83"))
                self.monthly_table.setItem(row_index, column, item)
