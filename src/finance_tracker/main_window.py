from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .chart import CashFlowChart
from .database import Database
from .forecast import ForecastInputs, add_months, build_forecast
from .panels import (
    EquityPanel,
    HouseholdPanel,
    IncomePanel,
    OneOffExpensePanel,
    RecurringExpensePanel,
)
from .ui_helpers import Card, SummaryPill, labelled, money


class MainWindow(QMainWindow):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.setWindowTitle("Finance Tracker")
        self.resize(1480, 980)
        self.setMinimumSize(1100, 760)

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
        start = date.today()
        months = int(self.horizon.currentData())
        inputs = ForecastInputs(
            monthly_incomes=self.database.monthly_incomes(),
            espp_offerings=self.database.espp_offerings(),
            rsu_vests=self.database.rsu_vests(),
            recurring_expenses=self.database.recurring_expenses(),
            one_off_expenses=self.database.one_off_expenses(),
            people=self.database.people(),
            stock=self.database.stock_assumption(),
            opening_espp_pots=self.equity_panel.opening_espp_pots(),
        )
        events = build_forecast(inputs, start, months)
        self.chart.set_forecast(events, start, add_months(start, months))

        net = events[-1].cumulative if events else 0.0
        people = self.database.people()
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
