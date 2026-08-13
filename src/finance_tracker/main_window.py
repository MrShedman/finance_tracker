from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import QEvent, QPoint, QThread, Qt
from PySide6.QtGui import QCloseEvent, QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QFrame,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .chart import CashFlowChart
from .database import Database
from .forecast import (
    ForecastInputs,
    add_months,
    build_forecast,
    first_negative_date,
    forecast_end,
    lowest_cash_point,
    monthly_forecast_rows,
)
from .monte_carlo import MonteCarloResult
from .panels import (
    EquityPanel,
    HouseholdPanel,
    IncomePanel,
    OneOffExpensePanel,
    RecurringExpensePanel,
)
from .scenario_store import restore_inputs, snapshot_inputs
from .simulation_worker import MonteCarloWorker
from .tax import uses_carried_forward_rules
from .ui_helpers import (
    Card,
    EditorStatus,
    ProgressButton,
    SummaryPill,
    labelled,
    money,
    signed_money,
    standard_table,
    table_item,
)


@dataclass(slots=True)
class _RowEditor:
    is_active: Callable[[], bool]
    status: EditorStatus
    clear: Callable[[], None]
    table: QWidget


class MainWindow(QMainWindow):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.setWindowTitle("Finance Tracker")
        self.resize(1480, 980)
        self.setMinimumSize(1180, 760)
        self._forecast_revision = 0
        self._simulation_run_revision = -1
        self._simulation_thread: QThread | None = None
        self._simulation_worker: MonteCarloWorker | None = None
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

        self.forecast_card = Card(
            "Household cash forecast",
            "Opening cash plus net payslips, equity and expected payments. Hover over the chart or inspect each monthly period.",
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
        self.forecast_card.body.addLayout(summaries)

        simulation_bar = QFrame()
        simulation_bar.setProperty("role", "controlBar")
        simulation_controls = QHBoxLayout(simulation_bar)
        simulation_controls.setContentsMargins(12, 9, 10, 9)
        simulation_controls.setSpacing(10)
        simulation_copy = QVBoxLayout()
        simulation_copy.setSpacing(1)
        simulation_title = QLabel("STOCK UNCERTAINTY")
        simulation_title.setProperty("role", "fieldLabel")
        simulation_copy.addWidget(simulation_title)
        self.simulation_status = QLabel()
        self.simulation_status.setProperty("role", "muted")
        self.simulation_status.setWordWrap(True)
        simulation_copy.addWidget(self.simulation_status)
        simulation_controls.addLayout(simulation_copy, 1)
        self.simulation_count = QComboBox()
        for value in (1_000, 2_500, 5_000):
            self.simulation_count.addItem(f"{value:,}", value)
        self.simulation_count.setCurrentIndex(1)
        simulation_controls.addWidget(labelled("Paths", self.simulation_count))
        self.run_simulation_button = ProgressButton("Run Monte Carlo")
        simulation_controls.addWidget(
            self.run_simulation_button, alignment=Qt.AlignmentFlag.AlignBottom
        )
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_label = QLabel("FORECAST VIEW")
        mode_label.setProperty("role", "fieldLabel")
        mode_row.addWidget(mode_label)
        self.baseline_mode_button = QPushButton("Baseline")
        self.baseline_mode_button.setProperty("role", "mode")
        self.simulation_mode_button = QPushButton("Simulation")
        self.simulation_mode_button.setProperty("role", "mode")
        self.simulation_mode_button.setEnabled(False)
        self.baseline_mode_button.clicked.connect(self.show_baseline)
        self.simulation_mode_button.clicked.connect(self.show_simulation)
        mode_row.addWidget(self.baseline_mode_button)
        mode_row.addWidget(self.simulation_mode_button)
        mode_row.addStretch()
        self.forecast_card.body.addLayout(mode_row)
        self.forecast_card.body.addWidget(simulation_bar)

        forecast_visuals = QSplitter(Qt.Orientation.Horizontal)
        forecast_visuals.setChildrenCollapsible(False)
        forecast_visuals.setHandleWidth(8)
        self.chart = CashFlowChart()
        forecast_visuals.addWidget(self.chart)
        self.monthly_table = standard_table(
            ["Month", "Pay", "Equity", "Spend", "Net", "Closing"],
            285,
        )
        self.monthly_table.set_edit_indicator(False)
        self.monthly_table.setMinimumWidth(470)
        self.monthly_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.monthly_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.monthly_table.horizontalHeader().setMinimumSectionSize(70)
        self.monthly_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.monthly_table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.ResizeToContents
        )
        self.monthly_table.horizontalHeader().setSectionResizeMode(
            5, QHeaderView.ResizeMode.ResizeToContents
        )
        self.monthly_table.verticalHeader().setDefaultSectionSize(27)
        forecast_visuals.addWidget(self.monthly_table)
        forecast_visuals.setStretchFactor(0, 3)
        forecast_visuals.setStretchFactor(1, 2)
        forecast_visuals.setSizes([780, 500])
        self.forecast_card.body.addWidget(forecast_visuals)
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
        self.run_simulation_button.clicked.connect(self.start_monte_carlo)
        self._configure_row_editor_dismissal()
        self._last_simulation_result: MonteCarloResult | None = None
        self._set_forecast_mode("baseline")
        self.refresh_forecast()

    def _configure_row_editor_dismissal(self) -> None:
        household = self.household_panel
        income = self.income_panel
        equity = self.equity_panel
        recurring = self.recurring_panel
        one_off = self.one_off_panel
        self._row_editors = (
            _RowEditor(
                lambda: household.selected_cash_id is not None,
                household.cash_status,
                household.clear_cash,
                household.cash_table,
            ),
            _RowEditor(
                lambda: income.selected_id is not None,
                income.editor_status,
                income.clear,
                income.table,
            ),
            _RowEditor(
                lambda: equity.selected_espp_id is not None,
                equity.espp_status,
                equity.clear_espp,
                equity.espp_table,
            ),
            _RowEditor(
                lambda: equity.selected_rsu_id is not None,
                equity.rsu_status,
                equity.clear_rsu,
                equity.rsu_table,
            ),
            _RowEditor(
                lambda: recurring.selected_id is not None,
                recurring.editor_status,
                recurring.clear,
                recurring.table,
            ),
            _RowEditor(
                lambda: one_off.selected_id is not None,
                one_off.editor_status,
                one_off.clear,
                one_off.table,
            ),
        )
        application = QApplication.instance()
        if application:
            application.installEventFilter(self)

    @staticmethod
    def _is_within(widget: QWidget, ancestor: QWidget) -> bool:
        current: QWidget | None = widget
        while current is not None:
            if current is ancestor:
                return True
            current = current.parentWidget()
        return False

    def _table_viewport_at(self, target: QWidget) -> QWidget | None:
        return next(
            (
                editor.table
                for editor in self._row_editors
                if self._is_within(target, editor.table.viewport())
            ),
            None,
        )

    def _row_table_at(self, target: QWidget, global_position: QPoint) -> QWidget | None:
        table = self._table_viewport_at(target)
        if table is None:
            return None
        viewport_position = table.viewport().mapFromGlobal(global_position)
        return table if table.indexAt(viewport_position).isValid() else None

    def _handle_row_editor_click(
        self,
        target: QWidget,
        row_table: QWidget | None = None,
    ) -> bool:
        active = [editor for editor in self._row_editors if editor.is_active()]
        if not active:
            return False

        outside_dirty_editor = any(
            editor.status.is_dirty
            and not any(
                self._is_within(target, widget)
                for widget in editor.status.editor_widgets
            )
            for editor in active
        )
        if outside_dirty_editor and self._table_viewport_at(target) is not None:
            for editor in active:
                if editor.status.is_dirty:
                    editor.status.mark_switch_blocked()
            return True

        for editor in active:
            inside_editor = any(
                self._is_within(target, widget)
                for widget in editor.status.editor_widgets
            )
            switching_rows = row_table is editor.table
            if (
                not inside_editor
                and not switching_rows
                and not editor.status.is_dirty
            ):
                editor.clear()
        return False

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and isinstance(watched, QWidget)
            and watched.window() is self
            and self._handle_row_editor_click(
                watched,
                self._row_table_at(watched, event.globalPosition().toPoint()),
            )
        ):
            return True
        return super().eventFilter(watched, event)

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
        self.simulation_mode_button.setEnabled(False)
        self._set_forecast_mode("baseline")
        self._current_events = events
        self._forecast_start = start
        self._forecast_end = end
        self.chart.set_forecast(
            events,
            start,
            end,
            inputs.opening_balance,
        )
        self._populate_monthly_table(events, inputs, start, months)
        self._update_rules_note(start, end)

        closing = events[-1].cumulative if events else inputs.opening_balance
        pay = sum(item.amount for item in events if item.category == "Income")
        equity = sum(item.amount for item in events if item.category == "Equity")
        outgoings = -sum(
            item.amount
            for item in events
            if item.amount < 0 and item.category not in {"Income", "Equity"}
        )
        shortfall_date = (
            start if inputs.opening_balance < 0 else first_negative_date(events)
        )
        lowest_cash, lowest_date = lowest_cash_point(
            events, inputs.opening_balance
        )
        runway = (
            shortfall_date.strftime("%d %b %y")
            if shortfall_date
            else f"{months}+ months"
        )
        self.opening_summary.value.setText(money(inputs.opening_balance))
        self.closing_summary.title.setText("CLOSING CASH")
        self.closing_summary.value.setText(money(closing))
        self.closing_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if closing >= 0 else '#FF7C83'};"
        )
        self.runway_summary.title.setText("CASH RUNWAY")
        self.runway_summary.value.setText(runway)
        self.runway_summary.setToolTip(
            f"Lowest forecast cash: {money(lowest_cash)}"
            + (f" on {lowest_date:%d %b %Y}" if lowest_date else " at the start")
        )
        self.pay_summary.value.setText(money(pay))
        self.equity_summary.value.setText(money(equity))
        self.expense_summary.value.setText(money(outgoings))
        self.closing_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if closing >= 0 else '#FF7C83'};"
        )
        self.runway_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if shortfall_date is None else '#FF7C83'};"
        )
        self._sync_sticky_summary()

    def _set_forecast_mode(self, mode: str) -> None:
        for button, active in (
            (self.baseline_mode_button, mode == "baseline"),
            (self.simulation_mode_button, mode == "simulation"),
        ):
            button.setProperty("active", "true" if active else "false")
            button.style().unpolish(button)
            button.style().polish(button)
        self.sticky_view.setText(mode.upper())

    def _sync_sticky_summary(self) -> None:
        self.sticky_closing_title.setText(self.closing_summary.title.text())
        self.sticky_closing_value.setText(self.closing_summary.value.text())
        self.sticky_closing_value.setStyleSheet(
            self.closing_summary.value.styleSheet()
        )
        self.sticky_risk_title.setText(self.runway_summary.title.text())
        self.sticky_risk_value.setText(self.runway_summary.value.text())
        self.sticky_risk_value.setStyleSheet(self.runway_summary.value.styleSheet())

    def show_baseline(self) -> None:
        inputs = self._forecast_inputs()
        events = build_forecast(
            inputs, self._forecast_start, int(self.horizon.currentData())
        )
        self._current_events = events
        self.chart.set_forecast(
            events,
            self._forecast_start,
            self._forecast_end,
            inputs.opening_balance,
        )
        self._populate_monthly_table(
            events,
            inputs,
            self._forecast_start,
            int(self.horizon.currentData()),
        )
        closing = events[-1].cumulative if events else inputs.opening_balance
        shortfall_date = (
            self._forecast_start
            if inputs.opening_balance < 0
            else first_negative_date(events)
        )
        self.closing_summary.title.setText("CLOSING CASH")
        self.closing_summary.value.setText(money(closing))
        self.runway_summary.title.setText("CASH RUNWAY")
        self.runway_summary.value.setText(
            shortfall_date.strftime("%d %b %y")
            if shortfall_date
            else f"{self.horizon.currentData()}+ months"
        )
        self.runway_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if shortfall_date is None else '#FF7C83'};"
        )
        self._set_forecast_mode("baseline")
        self._sync_sticky_summary()

    def show_simulation(self) -> None:
        result = self._last_simulation_result
        if not result or not self._active_inputs:
            return
        self.chart.set_monte_carlo(
            self._current_events,
            result,
            self._forecast_start,
            self._forecast_end,
            self._active_inputs.opening_balance,
        )
        self._populate_monte_carlo_table(result, self._active_inputs)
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
            f"color: {'#5DE3A1' if result.probability_cash_shortfall == 0 else '#FFB86B'};"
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

    def _populate_monthly_table(
        self,
        events,
        inputs: ForecastInputs,
        start: date,
        months: int,
    ) -> None:
        rows = monthly_forecast_rows(
            events,
            start,
            months,
            inputs.opening_balance,
        )
        self._write_monthly_rows(rows)

    def _populate_monte_carlo_table(
        self,
        result: MonteCarloResult,
        inputs: ForecastInputs,
    ) -> None:
        rows = monthly_forecast_rows(
            self._current_events,
            self._forecast_start,
            int(self.horizon.currentData()),
            inputs.opening_balance,
        )
        for index, row in enumerate(rows):
            median_change = result.p50[index + 1] - result.p50[index]
            row.equity = median_change - row.income + row.spending
            row.net_change = median_change
            row.closing_balance = result.p50[index + 1]
        self._write_monthly_rows(rows, monte_carlo=True)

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
        if self._simulation_thread and self._simulation_thread.isRunning():
            self._simulation_thread.requestInterruption()
            self.run_simulation_button.set_stopping()
            self.simulation_status.setText(
                "Forecast changed · stopping the previous simulation…"
            )
        else:
            self.simulation_status.setText(self._simulation_help_text())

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
        self.run_simulation_button.start()
        self.simulation_count.setEnabled(False)
        self.simulation_status.setText(
            f"Calculating {simulations:,} coherent stock-price paths…"
        )
        thread.start()

    def _simulation_progress(self, percent: int) -> None:
        if self._simulation_run_revision == self._forecast_revision:
            self.run_simulation_button.set_progress(percent)

    def _simulation_finished(self, result: MonteCarloResult) -> None:
        if self._simulation_run_revision != self._forecast_revision:
            return
        assert self._active_inputs is not None
        self._last_simulation_result = result
        self.simulation_mode_button.setEnabled(True)
        self.chart.set_monte_carlo(
            self._current_events,
            result,
            self._forecast_start,
            self._forecast_end,
            self._active_inputs.opening_balance,
        )
        self._populate_monte_carlo_table(result, self._active_inputs)
        self.closing_summary.title.setText("MEDIAN CLOSING")
        self.closing_summary.value.setText(money(result.terminal_median))
        self.closing_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if result.terminal_median >= 0 else '#FF7C83'};"
        )
        self.runway_summary.title.setText("SHORTFALL RISK")
        self.runway_summary.value.setText(f"{result.probability_cash_shortfall:.1f}%")
        self.runway_summary.value.setStyleSheet(
            f"color: {'#5DE3A1' if result.probability_cash_shortfall == 0 else '#FFB86B'};"
        )
        self.simulation_status.setText(
            f"10–90% ending range {money(result.terminal_p10)} to "
            f"{money(result.terminal_p90)} · cash shortfall: "
            f"{result.probability_cash_shortfall:.1f}% · "
            f"monthly table: median · {result.simulations:,} paths in "
            f"{result.elapsed_seconds:.1f}s"
        )
        self._set_forecast_mode("simulation")
        self._sync_sticky_summary()

    def _simulation_failed(self, message: str) -> None:
        if self._simulation_run_revision == self._forecast_revision:
            self.simulation_status.setText(f"Simulation could not run: {message}")

    def _simulation_cancelled(self) -> None:
        if self._simulation_run_revision == self._forecast_revision:
            self.simulation_status.setText("Simulation cancelled.")

    def _simulation_thread_finished(self) -> None:
        self._simulation_thread = None
        self._simulation_worker = None
        self.run_simulation_button.reset()
        self.simulation_count.setEnabled(True)
        if self._simulation_run_revision != self._forecast_revision:
            self.simulation_status.setText(
                "Forecast changed · run Monte Carlo again for the updated inputs."
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.equity_panel.stop_market_fetch():
            self.statusBar().showMessage(
                "Waiting for the market-data download to finish before closing…"
            )
            event.ignore()
            return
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
