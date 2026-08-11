from __future__ import annotations

from datetime import date

from PySide6.QtCore import QThread, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .chart import CashFlowChart
from .database import Database
from .forecast import ForecastInputs, add_months, build_forecast
from .monte_carlo import MonteCarloResult
from .panels import (
    EquityPanel,
    HouseholdPanel,
    IncomePanel,
    OneOffExpensePanel,
    RecurringExpensePanel,
)
from .simulation_worker import MonteCarloWorker
from .ui_helpers import Card, SummaryPill, labelled, money


class MainWindow(QMainWindow):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.setWindowTitle("Finance Tracker")
        self.resize(1480, 980)
        self.setMinimumSize(1100, 760)
        self._forecast_revision = 0
        self._simulation_run_revision = -1
        self._simulation_thread: QThread | None = None
        self._simulation_worker: MonteCarloWorker | None = None
        self._current_events = []
        self._forecast_start = date.today()
        self._forecast_end = add_months(self._forecast_start, 12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setCentralWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        root = QVBoxLayout(content)
        root.setContentsMargins(22, 18, 22, 22)
        root.setSpacing(14)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        title = QLabel("Finance Tracker")
        title.setProperty("role", "title")
        subtitle = QLabel("UK household pay, equity and spending · stored in this project")
        subtitle.setProperty("role", "muted")
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading)
        header.addStretch()

        self.horizon = QComboBox()
        for value in (6, 12, 18, 24):
            self.horizon.addItem(f"{value} months", value)
        horizon_value = int(database.get_setting("horizon", "12"))
        horizon_index = self.horizon.findData(horizon_value)
        self.horizon.setCurrentIndex(max(0, horizon_index))

        header.addWidget(labelled("Forecast", self.horizon))
        root.addLayout(header)

        forecast_card = Card(
            "Cumulative net forecast",
            "Net payslips and vested equity move the line up; expected payments move it down. Hover over any point for detail.",
        )
        summaries = QHBoxLayout()
        summaries.setSpacing(9)
        self.net_summary = SummaryPill("Net change")
        people = database.people()
        self.primary_pay_summary = SummaryPill(f"{people[0].name} pay")
        self.partner_pay_summary = SummaryPill(f"{people[1].name} pay")
        self.equity_summary = SummaryPill("Equity events")
        self.expense_summary = SummaryPill("Outgoings")
        for summary in (
            self.net_summary,
            self.primary_pay_summary,
            self.partner_pay_summary,
            self.equity_summary,
            self.expense_summary,
        ):
            summaries.addWidget(summary)
        forecast_card.body.addLayout(summaries)

        simulation_controls = QHBoxLayout()
        simulation_controls.setSpacing(9)
        self.simulation_count = QComboBox()
        for value in (1_000, 2_500, 5_000):
            self.simulation_count.addItem(f"{value:,}", value)
        self.simulation_count.setCurrentIndex(1)
        simulation_controls.addWidget(labelled("Stock scenarios", self.simulation_count))
        self.run_simulation_button = QPushButton("Run Monte Carlo")
        self.run_simulation_button.setProperty("role", "primary")
        simulation_controls.addWidget(self.run_simulation_button)
        self.simulation_status = QLabel(
            "Uses the expected return and volatility to estimate the range of stock outcomes."
        )
        self.simulation_status.setProperty("role", "muted")
        self.simulation_status.setWordWrap(True)
        simulation_controls.addWidget(self.simulation_status, 1)
        forecast_card.body.addLayout(simulation_controls)

        self.chart = CashFlowChart()
        forecast_card.body.addWidget(self.chart)
        root.addWidget(forecast_card)

        self.household_panel = HouseholdPanel(database)
        self.income_panel = IncomePanel(database)
        self.equity_panel = EquityPanel(database)
        self.recurring_panel = RecurringExpensePanel(database)
        self.one_off_panel = OneOffExpensePanel(database)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        grid.addWidget(self.household_panel, 0, 0, 1, 2)
        grid.addWidget(self.income_panel, 1, 0, 1, 2)
        grid.addWidget(self.equity_panel, 2, 0, 1, 2)
        grid.addWidget(self.recurring_panel, 3, 0)
        grid.addWidget(self.one_off_panel, 3, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        footer = QLabel(
            "Planning estimate using 2026/27 standard UK rates · not tax advice"
        )
        footer.setProperty("role", "muted")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)

        self.statusBar().showMessage(f"Data: {database.path}")
        self.horizon.currentIndexChanged.connect(self.settings_changed)
        self.household_panel.changed.connect(self.household_changed)
        self.income_panel.changed.connect(self.refresh_forecast)
        self.equity_panel.changed.connect(self.refresh_forecast)
        self.recurring_panel.changed.connect(self.refresh_forecast)
        self.one_off_panel.changed.connect(self.refresh_forecast)
        self.run_simulation_button.clicked.connect(self.start_monte_carlo)
        self.refresh_forecast()

    def settings_changed(self) -> None:
        self.database.set_setting("horizon", self.horizon.currentData())
        self.refresh_forecast()

    def household_changed(self) -> None:
        self.income_panel.reload_people()
        self.income_panel.reload()
        self.equity_panel.reload_people()
        self.equity_panel.reload()
        self.refresh_forecast()

    def refresh_forecast(self) -> None:
        self._forecast_revision += 1
        self._clear_monte_carlo()
        start = date.today()
        months = int(self.horizon.currentData())
        inputs = self._forecast_inputs()
        events = build_forecast(inputs, start, months)
        end = add_months(start, months)
        self._current_events = events
        self._forecast_start = start
        self._forecast_end = end
        self.chart.set_forecast(events, start, end)

        net = events[-1].cumulative if events else 0.0
        people = inputs.people
        primary_pay = sum(
            item.amount
            for item in events
            if item.category == "Income" and item.person_id == people[0].id
        )
        partner_pay = sum(
            item.amount
            for item in events
            if item.category == "Income" and item.person_id == people[1].id
        )
        equity = sum(item.amount for item in events if item.category == "Equity")
        outgoings = -sum(
            item.amount
            for item in events
            if item.amount < 0 and item.category not in {"Income", "Equity"}
        )
        self.net_summary.title.setText("NET CHANGE")
        self.net_summary.value.setText(money(net))
        self.primary_pay_summary.title.setText(f"{people[0].name.upper()} PAY")
        self.partner_pay_summary.title.setText(f"{people[1].name.upper()} PAY")
        self.primary_pay_summary.value.setText(money(primary_pay))
        self.partner_pay_summary.value.setText(money(partner_pay))
        self.equity_summary.value.setText(money(equity))
        self.expense_summary.value.setText(money(outgoings))
        self.net_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if net >= 0 else '#FF7C83'};"
        )

    def _forecast_inputs(self) -> ForecastInputs:
        return ForecastInputs(
            monthly_incomes=self.database.monthly_incomes(),
            espp_offerings=self.database.espp_offerings(),
            rsu_vests=self.database.rsu_vests(),
            recurring_expenses=self.database.recurring_expenses(),
            one_off_expenses=self.database.one_off_expenses(),
            people=self.database.people(),
            stock=self.database.stock_assumption(),
            opening_espp_pots=self.equity_panel.opening_espp_pots(),
        )

    def _clear_monte_carlo(self) -> None:
        if self._simulation_thread and self._simulation_thread.isRunning():
            self._simulation_thread.requestInterruption()
            self.simulation_status.setText(
                "Forecast changed · stopping the previous simulation…"
            )
        else:
            self.simulation_status.setText(
                "Uses the expected return and volatility to estimate the range of stock outcomes."
            )

    def start_monte_carlo(self) -> None:
        if self._simulation_thread and self._simulation_thread.isRunning():
            return
        inputs = self._forecast_inputs()
        if inputs.stock.current_price <= 0:
            self.simulation_status.setText(
                "Set and save a current company share price before running the simulation."
            )
            return

        simulations = int(self.simulation_count.currentData())
        self._simulation_run_revision = self._forecast_revision
        thread = QThread(self)
        worker = MonteCarloWorker(
            inputs,
            self._forecast_start,
            int(self.horizon.currentData()),
            simulations,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._simulation_progress)
        worker.finished.connect(self._simulation_finished)
        worker.failed.connect(self._simulation_failed)
        worker.cancelled.connect(self._simulation_cancelled)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.cancelled.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        worker.cancelled.connect(worker.deleteLater)
        thread.finished.connect(self._simulation_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._simulation_thread = thread
        self._simulation_worker = worker
        self.run_simulation_button.setEnabled(False)
        self.run_simulation_button.setText("Running…")
        self.simulation_count.setEnabled(False)
        self.simulation_status.setText(f"Running {simulations:,} stock scenarios · 0%")
        thread.start()

    def _simulation_progress(self, percent: int) -> None:
        if self._simulation_run_revision == self._forecast_revision:
            simulations = int(self.simulation_count.currentData())
            self.simulation_status.setText(
                f"Running {simulations:,} stock scenarios · {percent}%"
            )

    def _simulation_finished(self, result: MonteCarloResult) -> None:
        if self._simulation_run_revision != self._forecast_revision:
            return
        self.chart.set_monte_carlo(
            self._current_events,
            result,
            self._forecast_start,
            self._forecast_end,
        )
        self.net_summary.title.setText("MEDIAN NET CHANGE")
        self.net_summary.value.setText(money(result.terminal_median))
        self.net_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if result.terminal_median >= 0 else '#FF7C83'};"
        )
        self.simulation_status.setText(
            f"10–90% ending range {money(result.terminal_p10)} to "
            f"{money(result.terminal_p90)} · below £0: "
            f"{result.probability_below_zero:.1f}% · "
            f"{result.simulations:,} paths in {result.elapsed_seconds:.1f}s"
        )

    def _simulation_failed(self, message: str) -> None:
        if self._simulation_run_revision == self._forecast_revision:
            self.simulation_status.setText(f"Simulation could not run: {message}")

    def _simulation_cancelled(self) -> None:
        if self._simulation_run_revision == self._forecast_revision:
            self.simulation_status.setText("Simulation cancelled.")

    def _simulation_thread_finished(self) -> None:
        self._simulation_thread = None
        self._simulation_worker = None
        self.run_simulation_button.setEnabled(True)
        self.run_simulation_button.setText("Run Monte Carlo")
        self.simulation_count.setEnabled(True)
        if self._simulation_run_revision != self._forecast_revision:
            self.simulation_status.setText(
                "Forecast changed · run Monte Carlo again for the updated inputs."
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._simulation_thread and self._simulation_thread.isRunning():
            self._simulation_thread.requestInterruption()
            self._simulation_thread.quit()
            if not self._simulation_thread.wait(5_000):
                self.simulation_status.setText(
                    "Waiting for the current simulation to stop before closing…"
                )
                event.ignore()
                return
        super().closeEvent(event)
