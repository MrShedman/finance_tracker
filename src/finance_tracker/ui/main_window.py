from __future__ import annotations

from datetime import date

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QFrame,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..database import Database
from ..forecast import (
    ForecastInputs,
    build_forecast,
    forecast_end,
)
from ..monte_carlo import MonteCarloResult
from .panels import (
    EquityPanel,
    HouseholdPanel,
    IncomePanel,
    OneOffExpensePanel,
    RecurringExpensePanel,
)
from ..scenario_store import restore_inputs, snapshot_inputs
from ..tax import uses_carried_forward_rules
from .editor_dismissal import EditorDismissalFilter, RowEditor
from .forecast_view import ForecastView
from .widgets import (
    labelled,
    money,
)
from .simulation_controller import SimulationController


class MainWindow(QMainWindow):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.setWindowTitle("Finance Tracker")
        self.resize(1480, 980)
        self.setMinimumSize(1180, 760)
        self._forecast_revision = 0
        self._current_events = []
        self._active_inputs: ForecastInputs | None = None
        self._forecast_start = date.today()
        self._forecast_end = forecast_end(self._forecast_start, 12)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setCentralWidget(self.scroll)
        self.content = QWidget()
        self.scroll.setWidget(self.content)
        root = QVBoxLayout(self.content)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(2)
        title = QLabel("Finance Tracker")
        title.setProperty("role", "title")
        subtitle = QLabel("UK household pay, equity and spending · stored in this project")
        subtitle.setProperty("role", "muted")
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading)
        header.addStretch()

        header_controls = QFrame()
        header_controls.setProperty("role", "toolbar")
        header_controls_layout = QHBoxLayout(header_controls)
        header_controls_layout.setContentsMargins(10, 7, 10, 7)
        header_controls_layout.setSpacing(7)

        self.scenario = QComboBox()
        self.scenario.setMinimumWidth(175)
        self.save_scenario_button = QPushButton("Save snapshot")
        self.save_scenario_button.setToolTip(
            "Save the current editable inputs as a forecast snapshot"
        )
        self.delete_scenario_button = QPushButton("Delete")
        self.delete_scenario_button.setProperty("role", "danger")
        self.delete_scenario_button.setToolTip("Delete the selected saved snapshot")
        header_controls_layout.addWidget(labelled("Scenario", self.scenario))
        header_controls_layout.addWidget(
            self.save_scenario_button, alignment=Qt.AlignmentFlag.AlignBottom
        )
        header_controls_layout.addWidget(
            self.delete_scenario_button, alignment=Qt.AlignmentFlag.AlignBottom
        )

        self.horizon = QComboBox()
        for value in (6, 12, 18, 24):
            self.horizon.addItem(f"{value} months", value)
        horizon_value = int(database.get_setting("horizon", "12"))
        horizon_index = self.horizon.findData(horizon_value)
        self.horizon.setCurrentIndex(max(0, horizon_index))
        header_controls_layout.addWidget(labelled("Forecast", self.horizon))
        header.addWidget(header_controls)
        root.addLayout(header)

        navigation = QFrame()
        navigation.setProperty("role", "controlBar")
        navigation_layout = QHBoxLayout(navigation)
        navigation_layout.setContentsMargins(8, 5, 8, 5)
        navigation_layout.setSpacing(2)
        self.section_buttons: dict[str, QPushButton] = {}
        for section in (
            "Forecast",
            "Household",
            "Income",
            "Equity",
            "Recurring",
            "One-off",
        ):
            button = QPushButton(section)
            button.setProperty("role", "nav")
            button.clicked.connect(
                lambda checked=False, target=section: self.scroll_to_section(target)
            )
            navigation_layout.addWidget(button)
            self.section_buttons[section] = button
        navigation_layout.addStretch()
        root.addWidget(navigation)

        self.forecast_card = ForecastView()
        root.addWidget(self.forecast_card)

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

        self.footer = QLabel()
        self.footer.setProperty("role", "muted")
        self.footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.footer)

        self.section_widgets = {
            "Forecast": self.forecast_card,
            "Household": self.household_panel,
            "Income": self.income_panel,
            "Equity": self.equity_panel,
            "Recurring": self.recurring_panel,
            "One-off": self.one_off_panel,
        }
        self.sticky_summary = self._create_sticky_summary()
        self.scroll.verticalScrollBar().valueChanged.connect(
            self._scroll_position_changed
        )

        self.statusBar().showMessage(f"Data: {database.path}")
        self._reload_scenarios()
        self.horizon.currentIndexChanged.connect(self.settings_changed)
        self.scenario.currentIndexChanged.connect(self.scenario_changed)
        self.save_scenario_button.clicked.connect(self.save_scenario)
        self.delete_scenario_button.clicked.connect(self.delete_scenario)
        self.household_panel.changed.connect(self.household_changed)
        self.income_panel.changed.connect(self.working_data_changed)
        self.equity_panel.changed.connect(self.working_data_changed)
        self.recurring_panel.changed.connect(self.working_data_changed)
        self.one_off_panel.changed.connect(self.working_data_changed)
        self.forecast_card.baseline_button.clicked.connect(self.show_baseline)
        self.forecast_card.simulation_button.clicked.connect(self.show_simulation)
        self.forecast_card.run_simulation_button.clicked.connect(
            self.start_monte_carlo
        )
        self._configure_row_editor_dismissal()
        self.simulation = SimulationController(self)
        self.simulation.progress.connect(self._simulation_progress)
        self.simulation.finished.connect(self._simulation_finished)
        self.simulation.failed.connect(self._simulation_failed)
        self.simulation.cancelled.connect(self._simulation_cancelled)
        self.simulation.stopped.connect(self._simulation_thread_finished)
        self._last_simulation_result: MonteCarloResult | None = None
        self._set_forecast_mode("baseline")
        self.refresh_forecast()

    def _configure_row_editor_dismissal(self) -> None:
        household = self.household_panel
        income = self.income_panel
        equity = self.equity_panel
        recurring = self.recurring_panel
        one_off = self.one_off_panel
        editors = (
            RowEditor(
                lambda: household.selected_cash_id is not None,
                household.cash_status,
                household.clear_cash,
                household.cash_table,
            ),
            RowEditor(
                lambda: income.selected_id is not None,
                income.editor_status,
                income.clear,
                income.table,
            ),
            RowEditor(
                lambda: equity.espp.selected_id is not None,
                equity.espp.status,
                equity.espp.clear,
                equity.espp.table,
            ),
            RowEditor(
                lambda: equity.rsu.selected_id is not None,
                equity.rsu.status,
                equity.rsu.clear,
                equity.rsu.table,
            ),
            RowEditor(
                lambda: recurring.selected_id is not None,
                recurring.editor_status,
                recurring.clear,
                recurring.table,
            ),
            RowEditor(
                lambda: one_off.selected_id is not None,
                one_off.editor_status,
                one_off.clear,
                one_off.table,
            ),
        )
        self.editor_dismissal = EditorDismissalFilter(self, editors)

    def _create_sticky_summary(self) -> QFrame:
        summary = QFrame(self.scroll.viewport())
        summary.setProperty("role", "sticky")
        layout = QHBoxLayout(summary)
        layout.setContentsMargins(14, 7, 14, 7)
        layout.setSpacing(18)
        label = QLabel("FORECAST")
        label.setProperty("role", "fieldLabel")
        layout.addWidget(label)
        self.sticky_closing_title = QLabel("CLOSING CASH")
        self.sticky_closing_title.setProperty("role", "stickyLabel")
        self.sticky_closing_value = QLabel("£0.00")
        self.sticky_closing_value.setProperty("role", "stickyValue")
        layout.addWidget(self.sticky_closing_title)
        layout.addWidget(self.sticky_closing_value)
        self.sticky_risk_title = QLabel("CASH RUNWAY")
        self.sticky_risk_title.setProperty("role", "stickyLabel")
        self.sticky_risk_value = QLabel("—")
        self.sticky_risk_value.setProperty("role", "stickyValue")
        layout.addWidget(self.sticky_risk_title)
        layout.addWidget(self.sticky_risk_value)
        layout.addStretch()
        self.sticky_view = QLabel("BASELINE")
        self.sticky_view.setProperty("role", "badge")
        layout.addWidget(self.sticky_view)
        summary.setFixedHeight(48)
        summary.hide()
        return summary

    def _reload_scenarios(self, selected_id: int | None = None) -> None:
        self.scenario.blockSignals(True)
        self.scenario.clear()
        self.scenario.addItem("Working data", None)
        for scenario in self.database.scenarios():
            self.scenario.addItem(scenario.name, scenario.id)
        index = self.scenario.findData(selected_id)
        self.scenario.setCurrentIndex(max(0, index))
        self.scenario.blockSignals(False)
        self.delete_scenario_button.setEnabled(self.scenario.currentData() is not None)

    def scroll_to_section(self, section: str) -> None:
        widget = self.section_widgets[section]
        target = widget.mapTo(self.content, QPoint(0, 0)).y() - 58
        self.scroll.verticalScrollBar().setValue(max(0, target))
        self._set_active_section(section)

    def _set_active_section(self, active: str) -> None:
        for name, button in self.section_buttons.items():
            button.setProperty("active", "true" if name == active else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def _scroll_position_changed(self, value: int) -> None:
        forecast_bottom = (
            self.forecast_card.mapTo(self.content, QPoint(0, 0)).y()
            + self.forecast_card.height()
        )
        show_sticky = value > forecast_bottom - 85
        self.sticky_summary.setVisible(show_sticky)
        if show_sticky:
            self.sticky_summary.setGeometry(
                12,
                8,
                max(300, self.scroll.viewport().width() - 24),
                48,
            )
            self.sticky_summary.raise_()

        viewport_top = value + 70
        active = "Forecast"
        previous_y = -1
        for name, widget in self.section_widgets.items():
            widget_y = widget.mapTo(self.content, QPoint(0, 0)).y()
            if widget_y <= viewport_top and widget_y > previous_y:
                active = name
                previous_y = widget_y
        self._set_active_section(active)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "sticky_summary") and self.sticky_summary.isVisible():
            self.sticky_summary.setGeometry(
                12,
                8,
                max(300, self.scroll.viewport().width() - 24),
                48,
            )

    def settings_changed(self) -> None:
        self.database.set_setting("horizon", self.horizon.currentData())
        self.refresh_forecast()

    def scenario_changed(self) -> None:
        self.delete_scenario_button.setEnabled(self.scenario.currentData() is not None)
        self.refresh_forecast()

    def save_scenario(self) -> None:
        name, accepted = QInputDialog.getText(
            self,
            "Save forecast scenario",
            "Scenario name:",
        )
        name = name.strip()
        if not accepted or not name:
            return
        existing = next(
            (
                scenario
                for scenario in self.database.scenarios()
                if scenario.name.casefold() == name.casefold()
            ),
            None,
        )
        if existing:
            if QMessageBox.question(
                self,
                "Replace scenario",
                f"Replace the saved scenario “{existing.name}” with the current inputs?",
            ) != QMessageBox.StandardButton.Yes:
                return
            name = existing.name
        scenario_id = self.database.save_scenario(
            name,
            snapshot_inputs(self._live_forecast_inputs()),
        )
        self._reload_scenarios(scenario_id)
        self.refresh_forecast()

    def delete_scenario(self) -> None:
        scenario_id = self.scenario.currentData()
        if scenario_id is None:
            return
        if QMessageBox.question(
            self,
            "Delete scenario",
            f"Delete the saved scenario “{self.scenario.currentText()}”?",
        ) == QMessageBox.StandardButton.Yes:
            self.database.delete("saved_scenarios", int(scenario_id))
            self._reload_scenarios()
            self.refresh_forecast()

    def household_changed(self) -> None:
        self.income_panel.reload_people()
        self.income_panel.reload()
        self.equity_panel.reload_people()
        self.equity_panel.reload()
        self.working_data_changed()

    def working_data_changed(self) -> None:
        if self.scenario.currentData() is not None:
            self.scenario.setCurrentIndex(0)
        else:
            self.refresh_forecast()

    def refresh_forecast(self) -> None:
        self._forecast_revision += 1
        self._clear_monte_carlo()
        start = date.today()
        months = int(self.horizon.currentData())
        inputs = self._forecast_inputs()
        events = build_forecast(inputs, start, months)
        end = forecast_end(start, months)
        self._active_inputs = inputs
        self._last_simulation_result = None
        self.forecast_card.simulation_button.setEnabled(False)
        self._set_forecast_mode("baseline")
        self._current_events = events
        self._forecast_start = start
        self._forecast_end = end
        self.forecast_card.show_baseline(
            events, inputs, start, end, months, full_summary=True
        )
        self._update_rules_note(start, end)
        self._sync_sticky_summary()

    def _set_forecast_mode(self, mode: str) -> None:
        self.forecast_card.set_mode(mode)
        self.sticky_view.setText(mode.upper())

    def _sync_sticky_summary(self) -> None:
        self.sticky_closing_title.setText(
            self.forecast_card.closing_summary.title.text()
        )
        self.sticky_closing_value.setText(
            self.forecast_card.closing_summary.value.text()
        )
        self.sticky_closing_value.setStyleSheet(
            self.forecast_card.closing_summary.value.styleSheet()
        )
        self.sticky_risk_title.setText(
            self.forecast_card.runway_summary.title.text()
        )
        self.sticky_risk_value.setText(
            self.forecast_card.runway_summary.value.text()
        )
        self.sticky_risk_value.setStyleSheet(
            self.forecast_card.runway_summary.value.styleSheet()
        )

    def show_baseline(self) -> None:
        inputs = self._forecast_inputs()
        events = build_forecast(
            inputs, self._forecast_start, int(self.horizon.currentData())
        )
        self._current_events = events
        self.forecast_card.show_baseline(
            events,
            inputs,
            self._forecast_start,
            self._forecast_end,
            int(self.horizon.currentData()),
        )
        self._set_forecast_mode("baseline")
        self._sync_sticky_summary()

    def show_simulation(self) -> None:
        result = self._last_simulation_result
        if not result or not self._active_inputs:
            return
        self.forecast_card.show_simulation(
            self._current_events,
            result,
            self._active_inputs,
            self._forecast_start,
            self._forecast_end,
            int(self.horizon.currentData()),
        )
        self._set_forecast_mode("simulation")
        self._sync_sticky_summary()

    def _update_rules_note(self, start: date, end: date) -> None:
        carried_forward = uses_carried_forward_rules(end)
        note = (
            "Published payroll rules are selected by payment date"
            + (
                "; later unpublished thresholds use the latest available year"
                if carried_forward
                else ""
            )
            + " · simplified PAYE estimate · not tax advice"
        )
        self.footer.setText(note)

    def _live_forecast_inputs(self) -> ForecastInputs:
        return ForecastInputs(
            monthly_incomes=self.database.monthly_incomes(),
            espp_offerings=self.database.espp_offerings(),
            rsu_vests=self.database.rsu_vests(),
            recurring_expenses=self.database.recurring_expenses(),
            one_off_expenses=self.database.one_off_expenses(),
            people=self.database.people(),
            stock=self.database.stock_assumption(),
            opening_espp_pots=self.equity_panel.opening_espp_pots(),
            opening_balance=self.database.opening_cash_balance(),
        )

    def _forecast_inputs(self) -> ForecastInputs:
        scenario_id = self.scenario.currentData()
        if scenario_id is not None:
            scenario = self.database.scenario(int(scenario_id))
            if scenario:
                return restore_inputs(scenario.snapshot)
        return self._live_forecast_inputs()

    def _simulation_help_text(self) -> str:
        if self.scenario.currentData() is not None:
            return (
                f"Viewing saved snapshot “{self.scenario.currentText()}”; "
                "the inputs below remain working data."
            )
        return (
            "Uses expected return and volatility to estimate stock uncertainty "
            "and cash-shortfall risk."
        )

    def _clear_monte_carlo(self) -> None:
        if self.simulation.is_running:
            self.simulation.cancel()
            self.forecast_card.run_simulation_button.set_stopping()
            self.forecast_card.simulation_status.setText(
                "Forecast changed · stopping the previous simulation…"
            )
        else:
            self.forecast_card.simulation_status.setText(
                self._simulation_help_text()
            )

    def start_monte_carlo(self) -> None:
        if self.simulation.is_running:
            return
        inputs = self._forecast_inputs()
        if inputs.stock.current_price <= 0:
            self.forecast_card.simulation_status.setText(
                "Set and save a current company share price before running the simulation."
            )
            return

        simulations = int(self.forecast_card.simulation_count.currentData())
        self.forecast_card.run_simulation_button.start()
        self.forecast_card.simulation_count.setEnabled(False)
        self.forecast_card.simulation_status.setText(
            f"Calculating {simulations:,} coherent stock-price paths…"
        )
        self.simulation.start(
            inputs,
            self._forecast_start,
            int(self.horizon.currentData()),
            simulations,
            self._forecast_revision,
        )

    def _simulation_progress(self, revision: int, percent: int) -> None:
        if revision == self._forecast_revision:
            self.forecast_card.run_simulation_button.set_progress(percent)

    def _simulation_finished(
        self, revision: int, result: MonteCarloResult
    ) -> None:
        if revision != self._forecast_revision:
            return
        assert self._active_inputs is not None
        self._last_simulation_result = result
        self.forecast_card.simulation_button.setEnabled(True)
        self.show_simulation()
        self.forecast_card.simulation_status.setText(
            f"10–90% ending range {money(result.terminal_p10)} to "
            f"{money(result.terminal_p90)} · cash shortfall: "
            f"{result.probability_cash_shortfall:.1f}% · "
            f"monthly table: median · {result.simulations:,} paths in "
            f"{result.elapsed_seconds:.1f}s"
        )

    def _simulation_failed(self, revision: int, message: str) -> None:
        if revision == self._forecast_revision:
            self.forecast_card.simulation_status.setText(
                f"Simulation could not run: {message}"
            )

    def _simulation_cancelled(self, revision: int) -> None:
        if revision == self._forecast_revision:
            self.forecast_card.simulation_status.setText("Simulation cancelled.")

    def _simulation_thread_finished(self, revision: int) -> None:
        self.forecast_card.run_simulation_button.reset()
        self.forecast_card.simulation_count.setEnabled(True)
        if revision != self._forecast_revision:
            self.forecast_card.simulation_status.setText(
                "Forecast changed · run Monte Carlo again for the updated inputs."
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.equity_panel.stop_market_fetch():
            self.statusBar().showMessage(
                "Waiting for the market-data download to finish before closing…"
            )
            event.ignore()
            return
        if not self.simulation.stop():
            self.forecast_card.simulation_status.setText(
                "Waiting for the current simulation to stop before closing…"
            )
            event.ignore()
            return
        super().closeEvent(event)
