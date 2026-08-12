from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import QDate, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from .database import Database
from .forecast import offering_start_for_purchase, pay_date, projected_stock_price
from .models import (
    CashAccount,
    EsppOffering,
    MonthlyIncome,
    OneOffExpense,
    Person,
    RecurringExpense,
    RsuVest,
    StockAssumption,
)
from .market_data import MarketDataError, MarketDataResult, compound_annual_growth
from .market_data_worker import MarketDataWorker
from .stock_chart import StockHistoryChart
from .tax import (
    REST_OF_UK,
    SCOTLAND,
    STUDENT_LOAN_PLANS,
    calculate_monthly_pay,
    normalise_tax_code,
)
from .ui_helpers import (
    Card,
    ProgressButton,
    add_editor_status,
    button_row,
    checkable_item,
    date_edit,
    labelled,
    money,
    money_spin,
    month_edit,
    number_spin,
    percent_spin,
    qdate_to_date,
    signed_percent_spin,
    set_editor_mode,
    set_row_muted,
    standard_table,
    table_item,
    volatility_spin,
)


def _set_date(widget, value: date) -> None:
    widget.setDate(QDate(value.year, value.month, value.day))


def _next_purchase_date(today: date) -> date:
    january = date(today.year, 1, 31)
    july = date(today.year, 7, 31)
    for candidate in (january, july, date(today.year + 1, 1, 31)):
        if candidate >= today:
            return candidate
    return date(today.year + 1, 7, 31)


class HouseholdPanel(Card):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__(
            "Household",
            "PAYE is estimated per person; enabled cash accounts set the forecast's opening balance.",
        )
        self.database = database
        self.name_fields: dict[int, QLineEdit] = {}
        self.region_fields: dict[int, QComboBox] = {}
        self.pay_day_fields: dict[int, QSpinBox] = {}
        self.tax_code_fields: dict[int, QLineEdit] = {}
        self.student_loan_fields: dict[int, QComboBox] = {}
        self.postgraduate_loan_fields: dict[int, QCheckBox] = {}
        self.selected_cash_id: int | None = None
        self.cash_items: dict[int, CashAccount] = {}

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(10)
        for row, person in enumerate(database.people()):
            assert person.id is not None
            role = QLabel("PRIMARY" if person.is_primary else "PARTNER")
            role.setProperty("role", "fieldLabel")
            name = QLineEdit(person.name)
            region = QComboBox()
            region.addItems((REST_OF_UK, SCOTLAND))
            region.setCurrentText(person.tax_region)
            pay_day = QSpinBox()
            pay_day.setRange(1, 31)
            pay_day.setPrefix("Day ")
            pay_day.setValue(person.pay_day)
            tax_code = QLineEdit(person.tax_code)
            tax_code.setPlaceholderText("1257L")
            tax_code.setMaxLength(12)
            student_loan = QComboBox()
            student_loan.addItems(STUDENT_LOAN_PLANS)
            student_loan.setCurrentText(person.student_loan_plan)
            postgraduate_loan = QCheckBox("Postgrad")
            postgraduate_loan.setChecked(person.postgraduate_loan)
            loan_container = QWidget()
            loan_layout = QHBoxLayout(loan_container)
            loan_layout.setContentsMargins(0, 0, 0, 0)
            loan_layout.setSpacing(6)
            loan_layout.addWidget(student_loan)
            loan_layout.addWidget(postgraduate_loan)
            self.name_fields[person.id] = name
            self.region_fields[person.id] = region
            self.pay_day_fields[person.id] = pay_day
            self.tax_code_fields[person.id] = tax_code
            self.student_loan_fields[person.id] = student_loan
            self.postgraduate_loan_fields[person.id] = postgraduate_loan
            form.addWidget(role, row, 0)
            form.addWidget(labelled("Name", name), row, 1)
            form.addWidget(labelled("Tax region", region), row, 2)
            form.addWidget(labelled("Tax code", tax_code), row, 3)
            form.addWidget(labelled("Student loans", loan_container), row, 4)
            form.addWidget(labelled("Pay day", pay_day), row, 5)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(2, 2)
        self.body.addLayout(form)
        controls, save, _, _ = button_row("Save household")
        self.household_save = save
        controls.layout().itemAt(1).widget().hide()
        controls.layout().itemAt(3).widget().hide()
        save.clicked.connect(self.save)
        household_fields = (
            *self.name_fields.values(),
            *self.region_fields.values(),
            *self.tax_code_fields.values(),
            *self.student_loan_fields.values(),
            *self.postgraduate_loan_fields.values(),
            *self.pay_day_fields.values(),
        )
        self.household_status = add_editor_status(controls, *household_fields)
        self.body.addWidget(controls)

        cash_title = QLabel("OPENING CASH ACCOUNTS")
        cash_title.setProperty("role", "fieldLabel")
        self.body.addWidget(cash_title)
        self.cash_name = QLineEdit()
        self.cash_name.setPlaceholderText("e.g. Current account")
        self.cash_balance = money_spin(100_000_000)
        cash_form = QGridLayout()
        cash_form.setContentsMargins(0, 0, 0, 0)
        cash_form.setHorizontalSpacing(8)
        cash_form.addWidget(labelled("Account", self.cash_name), 0, 0)
        cash_form.addWidget(labelled("Current balance", self.cash_balance), 0, 1)
        cash_form.setColumnStretch(0, 2)
        cash_form.setColumnStretch(1, 1)
        self.body.addLayout(cash_form)
        cash_controls, cash_save, cash_clear, cash_delete = button_row(
            "Save account"
        )
        self.cash_save_button = cash_save
        self.cash_delete_button = cash_delete
        self.cash_status = add_editor_status(
            cash_controls, self.cash_name, self.cash_balance
        )
        cash_save.clicked.connect(self.save_cash)
        cash_clear.clicked.connect(self.clear_cash)
        cash_delete.clicked.connect(self.delete_cash)
        self.body.addWidget(cash_controls)
        self.cash_table = standard_table(
            ["On", "Account", "Balance"],
            82,
            "No cash accounts yet · add the account balances included in your forecast",
        )
        self.cash_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.cash_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.cash_table.cellClicked.connect(self.load_cash)
        self.cash_table.itemChanged.connect(self.toggle_cash)
        self.body.addWidget(self.cash_table)
        set_editor_mode(
            self.cash_save_button, self.cash_delete_button, False, "account"
        )
        self.reload_cash()

    def save(self) -> None:
        for person in self.database.people():
            assert person.id is not None
            person.name = self.name_fields[person.id].text().strip() or (
                "Me" if person.is_primary else "Partner"
            )
            person.tax_region = self.region_fields[person.id].currentText()
            person.pay_day = self.pay_day_fields[person.id].value()
            person.tax_code = normalise_tax_code(
                self.tax_code_fields[person.id].text()
            )
            self.tax_code_fields[person.id].setText(person.tax_code)
            person.student_loan_plan = self.student_loan_fields[
                person.id
            ].currentText()
            person.postgraduate_loan = self.postgraduate_loan_fields[
                person.id
            ].isChecked()
            self.database.save_person(person)
        self.household_status.mark_saved("Household saved")
        self.changed.emit()

    def save_cash(self) -> None:
        name = self.cash_name.text().strip()
        if not name:
            QMessageBox.information(self, "Account name needed", "Enter an account name.")
            return
        enabled = (
            self.cash_items[self.selected_cash_id].enabled
            if self.selected_cash_id in self.cash_items
            else True
        )
        self.database.save_cash_account(
            CashAccount(
                self.selected_cash_id,
                name,
                self.cash_balance.value(),
                enabled,
            )
        )
        self.clear_cash()
        self.reload_cash()
        self.cash_status.mark_saved("Account saved")
        self.changed.emit()

    def clear_cash(self) -> None:
        self.selected_cash_id = None
        self.cash_name.clear()
        self.cash_balance.setValue(0)
        self.cash_table.clearSelection()
        set_editor_mode(
            self.cash_save_button, self.cash_delete_button, False, "account"
        )
        self.cash_status.mark_clean()

    def delete_cash(self) -> None:
        if self.selected_cash_id is None:
            return
        if QMessageBox.question(
            self,
            "Delete account",
            "Delete the selected opening cash account?",
        ) == QMessageBox.StandardButton.Yes:
            self.database.delete("cash_accounts", self.selected_cash_id)
            self.clear_cash()
            self.reload_cash()
            self.changed.emit()

    def reload_cash(self) -> None:
        rows = self.database.cash_accounts()
        self.cash_items = {item.id: item for item in rows if item.id is not None}
        self.cash_table.blockSignals(True)
        self.cash_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            assert item.id is not None
            self.cash_table.setItem(row, 0, checkable_item(item.enabled, item.id))
            self.cash_table.setItem(row, 1, table_item(item.name))
            self.cash_table.setItem(
                row, 2, table_item(money(item.balance), right_aligned=True)
            )
            set_row_muted(self.cash_table, row, not item.enabled)
        self.cash_table.blockSignals(False)

    def toggle_cash(self, table_item) -> None:
        if table_item.column() != 0:
            return
        item = self.cash_items.get(table_item.data(Qt.ItemDataRole.UserRole))
        if not item:
            return
        enabled = table_item.checkState() == Qt.CheckState.Checked
        if item.enabled != enabled:
            item.enabled = enabled
            self.database.save_cash_account(item)
            set_row_muted(self.cash_table, table_item.row(), not enabled)
            self.changed.emit()

    def load_cash(self, row: int, column: int) -> None:
        item = self.cash_items.get(
            self.cash_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        )
        if not item:
            return
        self.selected_cash_id = item.id
        self.cash_name.setText(item.name)
        self.cash_balance.setValue(item.balance)
        set_editor_mode(
            self.cash_save_button, self.cash_delete_button, True, "account"
        )
        self.cash_status.mark_editing()


class IncomePanel(Card):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__(
            "Monthly income plan",
            "Choose a person and add only months that change. The latest plan carries forward.",
        )
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, MonthlyIncome] = {}
        self.person = QComboBox()
        self.month = month_edit()
        self.salary = money_spin()
        self.additional = money_spin()
        self.bik = money_spin(1_000_000)
        self.pension = percent_spin()
        self.espp = percent_spin()
        self.reload_people()

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Person", self.person), 0, 0)
        form.addWidget(labelled("Effective month", self.month), 0, 1)
        form.addWidget(labelled("Annual salary", self.salary), 0, 2)
        form.addWidget(labelled("Additional pay", self.additional), 0, 3)
        form.addWidget(labelled("BIK / month", self.bik), 0, 4)
        form.addWidget(labelled("Pension", self.pension), 0, 5)
        form.addWidget(labelled("ESPP", self.espp), 0, 6)
        self.body.addLayout(form)

        controls, save, clear, delete = button_row("Save pay plan")
        self.save_button = save
        self.delete_button = delete
        self.editor_status = add_editor_status(
            controls,
            self.person,
            self.month,
            self.salary,
            self.additional,
            self.bik,
            self.pension,
            self.espp,
        )
        save.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        delete.clicked.connect(self.delete)
        self.body.addWidget(controls)
        self.table = standard_table(
            ["Person", "Month", "Annual salary", "Extra", "BIK/mo", "Est. tax", "Est. NI", "Loans", "Pension", "ESPP", "Est. net"],
            155,
            "No monthly pay plans yet · add the first salary plan above",
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self.load_row)
        self.body.addWidget(self.table)
        note = QLabel(
            "Pension is salary sacrifice; ESPP is after tax. Student-loan deductions are estimated from NI-able monthly earnings."
        )
        note.setProperty("role", "muted")
        self.body.addWidget(note)
        set_editor_mode(self.save_button, self.delete_button, False, "pay plan")
        self.reload()

    def reload_people(self) -> None:
        selected = self.person.currentData() if self.person.count() else None
        self.person.clear()
        for person in self.database.people():
            self.person.addItem(person.name, person.id)
        index = self.person.findData(selected)
        if index >= 0:
            self.person.setCurrentIndex(index)

    def save(self) -> None:
        item = MonthlyIncome(
            id=self.selected_id,
            month=qdate_to_date(self.month.date()).replace(day=1),
            annual_salary=self.salary.value(),
            additional_pay=self.additional.value(),
            pension_percent=self.pension.value(),
            espp_percent=self.espp.value(),
            bik_monthly=self.bik.value(),
            person_id=int(self.person.currentData()),
        )
        self.database.save_monthly_income(item)
        self.clear()
        self.reload()
        self.editor_status.mark_saved("Pay plan saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.month.setDate(QDate.currentDate())
        for field in (self.salary, self.additional, self.bik, self.pension, self.espp):
            field.setValue(0)
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "pay plan")
        self.editor_status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if QMessageBox.question(self, "Delete pay plan", "Delete the selected monthly plan?") == QMessageBox.StandardButton.Yes:
            self.database.delete("monthly_income", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        people = {person.id: person for person in self.database.people()}
        rows = self.database.monthly_incomes()
        self.items = {item.id: item for item in rows if item.id is not None}
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            person = people[item.person_id]
            breakdown = calculate_monthly_pay(
                item,
                person.tax_region,
                person.tax_code,
                pay_date(item.month, person.pay_day),
                person.student_loan_plan,
                person.postgraduate_loan,
            )
            values = (
                person.name,
                item.month.strftime("%b %Y"),
                money(item.annual_salary),
                money(item.additional_pay),
                money(item.bik_monthly),
                money(breakdown.income_tax),
                money(breakdown.national_insurance),
                money(breakdown.student_loan + breakdown.postgraduate_loan),
                f"{item.pension_percent:g}%",
                f"{item.espp_percent:g}%",
                money(breakdown.net_cash),
            )
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column,
                    table_item(
                        value,
                        item.id if column == 0 else None,
                        right_aligned=column >= 2,
                    ),
                )

    def load_row(self, row: int, column: int) -> None:
        item = self.items.get(self.table.item(row, 0).data(256))
        if not item:
            return
        self.selected_id = item.id
        self.person.setCurrentIndex(self.person.findData(item.person_id))
        _set_date(self.month, item.month)
        self.salary.setValue(item.annual_salary)
        self.additional.setValue(item.additional_pay)
        self.bik.setValue(item.bik_monthly)
        self.pension.setValue(item.pension_percent)
        self.espp.setValue(item.espp_percent)
        set_editor_mode(self.save_button, self.delete_button, True, "pay plan")
        self.editor_status.mark_editing()


class EquityPanel(Card):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__(
            "Company equity",
            "Fetch a ticker in its listing currency; the stored forecast price and volatility are converted to GBP.",
        )
        self.database = database
        self.selected_espp_id: int | None = None
        self.selected_rsu_id: int | None = None
        self.espp_items: dict[int, EsppOffering] = {}
        self.rsu_items: dict[int, RsuVest] = {}
        self._market_thread: QThread | None = None
        self._market_worker: MarketDataWorker | None = None

        stock = database.stock_assumption()
        self.company_name = QLineEdit(stock.company_name)
        self.ticker = QLineEdit(stock.ticker)
        self.ticker.setPlaceholderText("e.g. MSFT or TSCO.L")
        self.ticker.setMaximumWidth(170)
        self.history_years = QComboBox()
        for years in (1, 3, 5):
            self.history_years.addItem(f"{years} year" if years == 1 else f"{years} years", years)
        history_index = self.history_years.findData(stock.history_years)
        self.history_years.setCurrentIndex(max(0, history_index))
        self.fetch_market_button = ProgressButton(
            "Fetch market data",
            running_text="Fetching",
            accessible_task="Market data download",
            minimum_width=165,
        )
        self.fetch_market_button.clicked.connect(self.fetch_market_data)
        self.current_price = money_spin()
        self.current_price.setValue(stock.current_price)
        self.price_date = date_edit()
        _set_date(self.price_date, stock.price_date)
        self.appreciation = signed_percent_spin()
        self.appreciation.setValue(stock.annual_appreciation)
        self.volatility = volatility_spin()
        self.volatility.setValue(stock.annual_volatility)
        cached_history = database.stock_price_history(stock.ticker)
        self.historical_appreciation = self._historical_appreciation(cached_history)
        self.historical_appreciation_label = QLabel("Historical CAGR —")
        self.historical_appreciation_label.setProperty("role", "fieldLabel")
        self.use_appreciation_button = QPushButton("Use in forecast")
        self._update_appreciation_button()
        self.use_appreciation_button.setToolTip(
            "Copy historical GBP CAGR into the editable forecast assumption"
        )
        self.use_appreciation_button.clicked.connect(self.use_historical_appreciation)
        stock_form = QGridLayout()
        stock_form.setContentsMargins(0, 0, 0, 0)
        stock_form.setHorizontalSpacing(8)
        stock_form.addWidget(labelled("Company", self.company_name), 0, 0, 1, 2)
        stock_form.addWidget(labelled("Yahoo ticker", self.ticker), 0, 2)
        stock_form.addWidget(labelled("Price history", self.history_years), 0, 3)
        stock_form.addWidget(self.fetch_market_button, 0, 4, alignment=Qt.AlignmentFlag.AlignBottom)
        stock_form.addWidget(labelled("Current price (GBP)", self.current_price), 1, 0)
        stock_form.addWidget(labelled("Price as of", self.price_date), 1, 1)
        stock_form.addWidget(labelled("Average appreciation", self.appreciation), 1, 2)
        stock_form.addWidget(labelled("Annual volatility", self.volatility), 1, 3)
        self.body.addLayout(stock_form)
        stock_controls, save_stock, _, _ = button_row("Save stock assumption")
        self.stock_save_button = save_stock
        stock_controls.layout().itemAt(1).widget().hide()
        stock_controls.layout().itemAt(3).widget().hide()
        self.stock_status = add_editor_status(
            stock_controls,
            self.company_name,
            self.ticker,
            self.history_years,
            self.current_price,
            self.price_date,
            self.appreciation,
            self.volatility,
        )
        save_stock.clicked.connect(self.save_stock)
        self.body.addWidget(stock_controls)
        market_status_row = QHBoxLayout()
        self.market_badge = QLabel()
        self.market_badge.setProperty("role", "badge")
        self._set_market_badge(stock)
        market_status_row.addWidget(self.market_badge)
        self.market_status = QLabel(self._saved_market_status(stock))
        self.market_status.setProperty("role", "muted")
        self.market_status.setWordWrap(True)
        market_status_row.addWidget(self.market_status, 1)
        self.body.addLayout(market_status_row)
        self.history_chart = StockHistoryChart()
        self.history_chart.set_history(cached_history)
        self.body.addWidget(self.history_chart)
        appreciation_row = QHBoxLayout()
        appreciation_label = QLabel(
            "Historical appreciation is GBP CAGR; past performance is not indicative of future returns."
        )
        appreciation_label.setProperty("role", "muted")
        appreciation_label.setWordWrap(True)
        appreciation_row.addWidget(appreciation_label, 1)
        appreciation_row.addWidget(self.historical_appreciation_label)
        appreciation_row.addWidget(self.use_appreciation_button)
        self.body.addLayout(appreciation_row)

        self.owner = QComboBox()
        self.opening_pot = money_spin()
        self.reload_people()
        self.owner.currentIndexChanged.connect(self.load_opening_pot)
        self.opening_pot.editingFinished.connect(self.save_opening_pot)
        owner_row = QHBoxLayout()
        owner_row.addWidget(labelled("Employee", self.owner))
        owner_row.addWidget(labelled("ESPP pot at forecast start", self.opening_pot))
        owner_row.addStretch()
        self.body.addLayout(owner_row)
        self.load_opening_pot()

        espp_title = QLabel("ESPP PURCHASE")
        espp_title.setProperty("role", "fieldLabel")
        self.body.addWidget(espp_title)
        purchase = _next_purchase_date(date.today())
        self.espp_start_date = date_edit()
        _set_date(self.espp_start_date, offering_start_for_purchase(purchase))
        self.espp_date = date_edit()
        _set_date(self.espp_date, purchase)
        self.espp_date.dateChanged.connect(self.infer_offering_start)
        espp_form = QGridLayout()
        espp_form.setContentsMargins(0, 0, 0, 0)
        espp_form.setHorizontalSpacing(8)
        espp_form.addWidget(labelled("Offering starts", self.espp_start_date), 0, 0)
        espp_form.addWidget(labelled("Purchase date", self.espp_date), 0, 1)
        self.body.addLayout(espp_form)
        controls, save, clear, delete = button_row("Save ESPP purchase")
        self.espp_save_button = save
        self.espp_delete_button = delete
        self.espp_status = add_editor_status(
            controls, self.owner, self.espp_start_date, self.espp_date
        )
        save.clicked.connect(self.save_espp)
        clear.clicked.connect(self.clear_espp)
        delete.clicked.connect(self.delete_espp)
        self.body.addWidget(controls)
        self.espp_table = standard_table(
            ["Person", "Offering start", "Purchase", "Est. start", "Est. end", "Buy at"],
            105,
            "No ESPP purchases planned · add the next offering above",
        )
        self.espp_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.espp_table.cellClicked.connect(self.load_espp)
        self.body.addWidget(self.espp_table)

        rsu_title = QLabel("RSU VEST")
        rsu_title.setProperty("role", "fieldLabel")
        self.body.addWidget(rsu_title)
        self.rsu_date = date_edit()
        self.rsu_shares = number_spin()
        self.rsu_note = QLineEdit()
        self.rsu_note.setPlaceholderText("Optional note")
        rsu_form = QGridLayout()
        rsu_form.setContentsMargins(0, 0, 0, 0)
        rsu_form.setHorizontalSpacing(8)
        rsu_form.addWidget(labelled("Vest date", self.rsu_date), 0, 0)
        rsu_form.addWidget(labelled("Shares", self.rsu_shares), 0, 1)
        rsu_form.addWidget(labelled("Note", self.rsu_note), 0, 2)
        self.body.addLayout(rsu_form)
        controls, save, clear, delete = button_row("Save RSU vest")
        self.rsu_save_button = save
        self.rsu_delete_button = delete
        self.rsu_status = add_editor_status(
            controls, self.owner, self.rsu_date, self.rsu_shares, self.rsu_note
        )
        save.clicked.connect(self.save_rsu)
        clear.clicked.connect(self.clear_rsu)
        delete.clicked.connect(self.delete_rsu)
        self.body.addWidget(controls)
        self.rsu_table = standard_table(
            ["Person", "Vest", "Shares", "Est. price", "Est. gross"],
            105,
            "No RSU vests added · enter the first vest above",
        )
        self.rsu_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rsu_table.cellClicked.connect(self.load_rsu)
        self.body.addWidget(self.rsu_table)
        set_editor_mode(
            self.espp_save_button, self.espp_delete_button, False, "ESPP purchase"
        )
        set_editor_mode(
            self.rsu_save_button, self.rsu_delete_button, False, "RSU vest"
        )
        self.reload()

    def reload_people(self) -> None:
        selected = self.owner.currentData() if self.owner.count() else None
        self.owner.blockSignals(True)
        self.owner.clear()
        for person in self.database.people():
            self.owner.addItem(person.name, person.id)
        index = self.owner.findData(selected)
        self.owner.setCurrentIndex(max(0, index))
        self.owner.blockSignals(False)
        self.load_opening_pot()

    def save_stock(self) -> None:
        if self.current_price.value() <= 0:
            QMessageBox.information(self, "Share price needed", "Enter the current company share price.")
            return
        previous = self.database.stock_assumption()
        ticker = self.ticker.text().strip().upper()
        price_date = qdate_to_date(self.price_date.date())
        same_market_quote = bool(
            ticker
            and ticker == previous.ticker
            and abs(self.current_price.value() - previous.current_price) < 0.005
            and price_date == previous.price_date
        )
        self.database.save_stock_assumption(
            StockAssumption(
                self.company_name.text().strip() or "Company stock",
                self.current_price.value(),
                price_date,
                self.appreciation.value(),
                self.volatility.value(),
                ticker=ticker,
                quote_currency=previous.quote_currency if same_market_quote else "GBP",
                native_price=previous.native_price if same_market_quote else self.current_price.value(),
                fx_rate_to_gbp=previous.fx_rate_to_gbp if same_market_quote else 1.0,
                history_years=int(self.history_years.currentData()),
            )
        )
        cached_history = self.database.stock_price_history(ticker)
        self.historical_appreciation = self._historical_appreciation(cached_history)
        self._update_appreciation_button()
        self.history_chart.set_history(cached_history)
        self.market_status.setText(
            self._saved_market_status(self.database.stock_assumption())
        )
        self._set_market_badge(self.database.stock_assumption())
        self.stock_status.mark_saved("Stock assumptions saved")
        self.reload()
        self.changed.emit()

    def fetch_market_data(self) -> None:
        ticker = self.ticker.text().strip().upper()
        if not ticker:
            self.market_status.setText("Enter a Yahoo Finance ticker first.")
            return
        if self._market_thread and self._market_thread.isRunning():
            return
        thread = QThread(self)
        worker = MarketDataWorker(ticker, int(self.history_years.currentData()))
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self.fetch_market_button.set_progress)
        worker.finished.connect(self._market_data_finished)
        worker.failed.connect(self._market_data_failed)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._market_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._market_thread = thread
        self._market_worker = worker
        self.fetch_market_button.start()
        self.market_status.setText(
            f"Downloading {int(self.history_years.currentData())} years of {ticker} prices and live GBP conversion…"
        )
        thread.start()

    def _market_data_finished(self, result: MarketDataResult) -> None:
        self.current_price.setValue(result.gbp_price)
        _set_date(self.price_date, result.price_date)
        self.volatility.setValue(result.annual_volatility)
        self.historical_appreciation = result.historical_appreciation
        self._update_appreciation_button()
        self.ticker.setText(result.ticker)
        self.database.replace_stock_price_history(result.ticker, result.history)
        self.database.set_setting(
            "market_data_fetched_at", datetime.now().isoformat(timespec="seconds")
        )
        self.database.save_stock_assumption(
            StockAssumption(
                company_name=self.company_name.text().strip() or result.ticker,
                current_price=result.gbp_price,
                price_date=result.price_date,
                annual_appreciation=self.appreciation.value(),
                annual_volatility=result.annual_volatility,
                ticker=result.ticker,
                quote_currency=result.quote_currency,
                native_price=result.native_price,
                fx_rate_to_gbp=result.fx_rate_to_gbp,
                history_years=result.history_years,
            )
        )
        self.market_status.setText(self._market_result_status(result))
        self._set_market_badge(self.database.stock_assumption(), live=True)
        self.stock_status.mark_saved("Market data saved")
        self.history_chart.set_history(result.history)
        self.reload()
        self.changed.emit()

    def use_historical_appreciation(self) -> None:
        if self.historical_appreciation is None:
            return
        self.appreciation.setValue(self.historical_appreciation)
        self.save_stock()

    def _update_appreciation_button(self) -> None:
        if self.historical_appreciation is None:
            self.historical_appreciation_label.setText("Historical CAGR —")
            self.use_appreciation_button.setEnabled(False)
        else:
            self.historical_appreciation_label.setText(
                f"Historical CAGR {self.historical_appreciation:+.2f}%"
            )
            self.use_appreciation_button.setEnabled(True)

    @staticmethod
    def _historical_appreciation(history) -> float | None:
        try:
            return compound_annual_growth(history)
        except MarketDataError:
            return None

    def _market_data_failed(self, message: str) -> None:
        self.market_status.setText(
            f"Market update failed: {message} Manual GBP inputs are unchanged."
        )
        self.market_badge.setText("UPDATE FAILED")
        self._set_badge_state("cached")

    def _market_thread_finished(self) -> None:
        self._market_thread = None
        self._market_worker = None
        self.fetch_market_button.reset()

    def _set_market_badge(
        self, stock: StockAssumption, *, live: bool = False
    ) -> None:
        if live:
            self.market_badge.setText("LIVE · JUST NOW")
            self._set_badge_state("live")
        elif stock.ticker and self.database.stock_price_history(stock.ticker):
            fetched_at = self.database.get_setting("market_data_fetched_at", "")
            self.market_badge.setText(
                f"CACHED · {self._relative_age(fetched_at)}"
                if fetched_at
                else "CACHED DATA"
            )
            self._set_badge_state("cached")
        elif stock.ticker and stock.native_price > 0 and stock.quote_currency != "GBP":
            self.market_badge.setText("SAVED QUOTE")
            self._set_badge_state("cached")
        else:
            self.market_badge.setText("MANUAL PRICE")
            self._set_badge_state("manual")

    @staticmethod
    def _relative_age(timestamp: str) -> str:
        try:
            elapsed = max(0, int((datetime.now() - datetime.fromisoformat(timestamp)).total_seconds()))
        except ValueError:
            return "SAVED"
        if elapsed < 60:
            return "JUST NOW"
        if elapsed < 3_600:
            return f"{elapsed // 60}M AGO"
        if elapsed < 86_400:
            return f"{elapsed // 3_600}H AGO"
        return f"{elapsed // 86_400}D AGO"

    def _set_badge_state(self, state: str) -> None:
        self.market_badge.setProperty("state", state)
        self.market_badge.style().unpolish(self.market_badge)
        self.market_badge.style().polish(self.market_badge)

    @staticmethod
    def _market_result_status(result: MarketDataResult) -> str:
        native = f"{result.native_price:,.2f} {result.quote_currency}"
        conversion = (
            "100 GBp = £1"
            if result.quote_currency == "GBp" or result.quote_currency.upper() == "GBX"
            else (
                "already quoted in GBP"
                if result.fx_rate_to_gbp == 1.0
                else f"live FX {result.fx_rate_to_gbp:.6f} GBP/{result.quote_currency}"
            )
        )
        return (
            f"{result.ticker}: {native} → £{result.gbp_price:,.2f} ({conversion}) · "
            f"{result.history_years}y GBP CAGR {result.historical_appreciation:+.2f}% · "
            f"volatility {result.annual_volatility:.2f}% · "
            f"as of {result.price_date:%d %b %Y}"
        )

    @staticmethod
    def _saved_market_status(stock: StockAssumption) -> str:
        if not stock.ticker:
            return "Manual GBP price. Enter a ticker to retrieve the latest price and volatility."
        native = f"{stock.native_price:,.2f} {stock.quote_currency}"
        return (
            f"Saved {stock.ticker}: {native} → £{stock.current_price:,.2f} · "
            f"{stock.history_years}y history · as of {stock.price_date:%d %b %Y}"
        )

    def stop_market_fetch(self) -> bool:
        if not self._market_thread or not self._market_thread.isRunning():
            return True
        self._market_thread.requestInterruption()
        self._market_thread.quit()
        return self._market_thread.wait(5_000)

    def infer_offering_start(self, value: QDate) -> None:
        start = offering_start_for_purchase(value.toPython())
        _set_date(self.espp_start_date, start)

    def load_opening_pot(self) -> None:
        person_id = self.owner.currentData()
        if person_id is not None:
            self.opening_pot.setValue(float(self.database.get_setting(f"opening_espp_pot_{person_id}", "0")))

    def save_opening_pot(self) -> None:
        person_id = self.owner.currentData()
        if person_id is not None:
            self.database.set_setting(f"opening_espp_pot_{person_id}", self.opening_pot.value())
            self.changed.emit()

    def opening_espp_pots(self) -> dict[int, float]:
        return {
            person.id: float(self.database.get_setting(f"opening_espp_pot_{person.id}", "0"))
            for person in self.database.people()
            if person.id is not None
        }

    def save_espp(self) -> None:
        self.database.save_espp_offering(
            EsppOffering(
                id=self.selected_espp_id,
                person_id=int(self.owner.currentData()),
                offering_start_date=qdate_to_date(self.espp_start_date.date()),
                purchase_date=qdate_to_date(self.espp_date.date()),
            )
        )
        self.clear_espp()
        self.reload()
        self.espp_status.mark_saved("ESPP purchase saved")
        self.changed.emit()

    def clear_espp(self) -> None:
        self.selected_espp_id = None
        purchase = _next_purchase_date(date.today())
        _set_date(self.espp_date, purchase)
        _set_date(self.espp_start_date, offering_start_for_purchase(purchase))
        self.espp_table.clearSelection()
        set_editor_mode(
            self.espp_save_button, self.espp_delete_button, False, "ESPP purchase"
        )
        self.espp_status.mark_clean()

    def delete_espp(self) -> None:
        if self.selected_espp_id is None:
            return
        if QMessageBox.question(self, "Delete ESPP purchase", "Delete the selected purchase?") == QMessageBox.StandardButton.Yes:
            self.database.delete("espp_offerings", self.selected_espp_id)
            self.clear_espp()
            self.reload()
            self.changed.emit()

    def save_rsu(self) -> None:
        if self.rsu_shares.value() <= 0:
            QMessageBox.information(self, "Vest details needed", "Enter the number of shares vesting.")
            return
        self.database.save_rsu_vest(
            RsuVest(
                id=self.selected_rsu_id,
                person_id=int(self.owner.currentData()),
                vest_date=qdate_to_date(self.rsu_date.date()),
                shares=self.rsu_shares.value(),
                note=self.rsu_note.text().strip(),
            )
        )
        self.clear_rsu()
        self.reload()
        self.rsu_status.mark_saved("RSU vest saved")
        self.changed.emit()

    def clear_rsu(self) -> None:
        self.selected_rsu_id = None
        self.rsu_date.setDate(QDate.currentDate())
        self.rsu_shares.setValue(0)
        self.rsu_note.clear()
        self.rsu_table.clearSelection()
        set_editor_mode(
            self.rsu_save_button, self.rsu_delete_button, False, "RSU vest"
        )
        self.rsu_status.mark_clean()

    def delete_rsu(self) -> None:
        if self.selected_rsu_id is None:
            return
        if QMessageBox.question(self, "Delete RSU vest", "Delete the selected vest?") == QMessageBox.StandardButton.Yes:
            self.database.delete("rsu_vests", self.selected_rsu_id)
            self.clear_rsu()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        people = {person.id: person for person in self.database.people()}
        stock = self.database.stock_assumption()
        offerings = self.database.espp_offerings()
        self.espp_items = {item.id: item for item in offerings if item.id is not None}
        self.espp_table.setRowCount(len(offerings))
        for row, item in enumerate(offerings):
            start_price = projected_stock_price(stock, item.offering_start_date)
            end_price = projected_stock_price(stock, item.purchase_date)
            values = (
                people[item.person_id].name,
                item.offering_start_date.strftime("%d %b %Y"),
                item.purchase_date.strftime("%d %b %Y"),
                money(start_price),
                money(end_price),
                money(min(start_price, end_price) * 0.85) if start_price and end_price else "—",
            )
            for column, value in enumerate(values):
                self.espp_table.setItem(
                    row,
                    column,
                    table_item(
                        value,
                        item.id if column == 0 else None,
                        right_aligned=column >= 3,
                    ),
                )

        vests = self.database.rsu_vests()
        self.rsu_items = {item.id: item for item in vests if item.id is not None}
        self.rsu_table.setRowCount(len(vests))
        for row, item in enumerate(vests):
            price = projected_stock_price(stock, item.vest_date)
            values = (people[item.person_id].name, item.vest_date.strftime("%d %b %Y"), f"{item.shares:g}", money(price), money(item.shares * price))
            for column, value in enumerate(values):
                self.rsu_table.setItem(
                    row,
                    column,
                    table_item(
                        value,
                        item.id if column == 0 else None,
                        right_aligned=column >= 2,
                    ),
                )

    def load_espp(self, row: int, column: int) -> None:
        item = self.espp_items.get(self.espp_table.item(row, 0).data(256))
        if item:
            self.selected_espp_id = item.id
            self.owner.setCurrentIndex(self.owner.findData(item.person_id))
            _set_date(self.espp_start_date, item.offering_start_date)
            _set_date(self.espp_date, item.purchase_date)
            set_editor_mode(
                self.espp_save_button,
                self.espp_delete_button,
                True,
                "ESPP purchase",
            )
            self.espp_status.mark_editing()

    def load_rsu(self, row: int, column: int) -> None:
        item = self.rsu_items.get(self.rsu_table.item(row, 0).data(256))
        if item:
            self.selected_rsu_id = item.id
            self.owner.setCurrentIndex(self.owner.findData(item.person_id))
            _set_date(self.rsu_date, item.vest_date)
            self.rsu_shares.setValue(item.shares)
            self.rsu_note.setText(item.note)
            set_editor_mode(
                self.rsu_save_button, self.rsu_delete_button, True, "RSU vest"
            )
            self.rsu_status.mark_editing()


class RecurringExpensePanel(Card):
    changed = Signal()
    CATEGORIES = ("Mortgage", "Bills", "Food", "Transport", "Insurance", "Subscriptions", "Other")

    def __init__(self, database: Database) -> None:
        super().__init__("Recurring outgoings", "Monthly bills, annual insurance and everything between.")
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, RecurringExpense] = {}
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Mortgage")
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(self.CATEGORIES)
        self.amount = money_spin()
        self.frequency = QComboBox()
        for label, months in (("Monthly", 1), ("Quarterly", 3), ("Every 6 months", 6), ("Yearly", 12)):
            self.frequency.addItem(label, months)
        self.next_due = date_edit()

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(7)
        form.addWidget(labelled("Name", self.name), 0, 0, 1, 2)
        form.addWidget(labelled("Category", self.category), 0, 2)
        form.addWidget(labelled("Amount", self.amount), 0, 3)
        form.addWidget(labelled("Periodicity", self.frequency), 1, 0, 1, 2)
        form.addWidget(labelled("Next due", self.next_due), 1, 2, 1, 2)
        self.body.addLayout(form)
        controls, save, clear, delete = button_row("Save recurring")
        self.save_button = save
        self.delete_button = delete
        self.editor_status = add_editor_status(
            controls,
            self.name,
            self.category,
            self.amount,
            self.frequency,
            self.next_due,
        )
        save.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        delete.clicked.connect(self.delete)
        self.body.addWidget(controls)
        self.table = standard_table(
            ["On", "Name", "Category", "Amount", "Period", "Next due"],
            145,
            "No recurring outgoings yet · add a mortgage, bill or subscription above",
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellClicked.connect(self.load_row)
        self.table.itemChanged.connect(self.toggle_enabled)
        self.body.addWidget(self.table)
        set_editor_mode(self.save_button, self.delete_button, False, "recurring")
        self.reload()

    def save(self) -> None:
        if not self.name.text().strip() or self.amount.value() <= 0:
            QMessageBox.information(self, "Expense details needed", "Enter a name and amount.")
            return
        item = RecurringExpense(
            self.selected_id,
            self.name.text().strip(),
            self.category.currentText().strip(),
            self.amount.value(),
            int(self.frequency.currentData()),
            qdate_to_date(self.next_due.date()),
            self.items[self.selected_id].enabled if self.selected_id in self.items else True,
        )
        self.database.save_recurring_expense(item)
        self.clear()
        self.reload()
        self.editor_status.mark_saved("Recurring payment saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.name.clear()
        self.category.setCurrentIndex(0)
        self.amount.setValue(0)
        self.frequency.setCurrentIndex(0)
        self.next_due.setDate(QDate.currentDate())
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "recurring")
        self.editor_status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if QMessageBox.question(self, "Delete expense", "Delete the selected recurring expense?") == QMessageBox.StandardButton.Yes:
            self.database.delete("recurring_expenses", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        rows = self.database.recurring_expenses()
        self.items = {item.id: item for item in rows if item.id is not None}
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            period = "Monthly" if item.frequency_months == 1 else f"Every {item.frequency_months} months"
            values = (item.name, item.category, money(item.amount), period, item.next_due.strftime("%d %b %Y"))
            self.table.setItem(row, 0, checkable_item(item.enabled, item.id))
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column + 1,
                    table_item(value, right_aligned=column == 2),
                )
            set_row_muted(self.table, row, not item.enabled)
        self.table.blockSignals(False)

    def toggle_enabled(self, table_item) -> None:
        if table_item.column() != 0:
            return
        item = self.items.get(table_item.data(Qt.ItemDataRole.UserRole))
        if not item:
            return
        enabled = table_item.checkState() == Qt.CheckState.Checked
        if item.enabled != enabled:
            item.enabled = enabled
            self.database.save_recurring_expense(item)
            set_row_muted(self.table, table_item.row(), not enabled)
            self.changed.emit()

    def load_row(self, row: int, column: int) -> None:
        item_id = self.table.item(row, 0).data(256)
        item = self.items.get(item_id)
        if not item:
            return
        self.selected_id = item.id
        self.name.setText(item.name)
        self.category.setCurrentText(item.category)
        self.amount.setValue(item.amount)
        index = self.frequency.findData(item.frequency_months)
        if index >= 0:
            self.frequency.setCurrentIndex(index)
        _set_date(self.next_due, item.next_due)
        set_editor_mode(self.save_button, self.delete_button, True, "recurring")
        self.editor_status.mark_editing()


class OneOffExpensePanel(Card):
    changed = Signal()
    CATEGORIES = ("Car", "Holiday", "Home", "Tax", "Health", "Gift", "Other")

    def __init__(self, database: Database) -> None:
        super().__init__("One-off payments", "Add larger expenses you know are coming up.")
        self.database = database
        self.selected_id: int | None = None
        self.items: dict[int, OneOffExpense] = {}
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Summer holiday")
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(self.CATEGORIES)
        self.amount = money_spin()
        self.due_date = date_edit()

        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Name", self.name), 0, 0)
        form.addWidget(labelled("Category", self.category), 0, 1)
        form.addWidget(labelled("Amount", self.amount), 0, 2)
        form.addWidget(labelled("Due date", self.due_date), 0, 3)
        self.body.addLayout(form)
        controls, save, clear, delete = button_row("Save one-off")
        self.save_button = save
        self.delete_button = delete
        self.editor_status = add_editor_status(
            controls, self.name, self.category, self.amount, self.due_date
        )
        save.clicked.connect(self.save)
        clear.clicked.connect(self.clear)
        delete.clicked.connect(self.delete)
        self.body.addWidget(controls)
        self.table = standard_table(
            ["On", "Name", "Category", "Amount", "Due date"],
            145,
            "No one-off payments planned · add a future purchase or event above",
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellClicked.connect(self.load_row)
        self.table.itemChanged.connect(self.toggle_enabled)
        self.body.addWidget(self.table)
        set_editor_mode(self.save_button, self.delete_button, False, "one-off")
        self.reload()

    def save(self) -> None:
        if not self.name.text().strip() or self.amount.value() <= 0:
            QMessageBox.information(self, "Payment details needed", "Enter a name and amount.")
            return
        item = OneOffExpense(
            self.selected_id,
            self.name.text().strip(),
            self.category.currentText().strip(),
            self.amount.value(),
            qdate_to_date(self.due_date.date()),
            self.items[self.selected_id].enabled if self.selected_id in self.items else True,
        )
        self.database.save_one_off_expense(item)
        self.clear()
        self.reload()
        self.editor_status.mark_saved("One-off payment saved")
        self.changed.emit()

    def clear(self) -> None:
        self.selected_id = None
        self.name.clear()
        self.category.setCurrentIndex(0)
        self.amount.setValue(0)
        self.due_date.setDate(QDate.currentDate())
        self.table.clearSelection()
        set_editor_mode(self.save_button, self.delete_button, False, "one-off")
        self.editor_status.mark_clean()

    def delete(self) -> None:
        if self.selected_id is None:
            return
        if QMessageBox.question(self, "Delete payment", "Delete the selected one-off payment?") == QMessageBox.StandardButton.Yes:
            self.database.delete("one_off_expenses", self.selected_id)
            self.clear()
            self.reload()
            self.changed.emit()

    def reload(self) -> None:
        rows = self.database.one_off_expenses()
        self.items = {item.id: item for item in rows if item.id is not None}
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = (item.name, item.category, money(item.amount), item.due_date.strftime("%d %b %Y"))
            self.table.setItem(row, 0, checkable_item(item.enabled, item.id))
            for column, value in enumerate(values):
                self.table.setItem(
                    row,
                    column + 1,
                    table_item(value, right_aligned=column == 2),
                )
            set_row_muted(self.table, row, not item.enabled)
        self.table.blockSignals(False)

    def toggle_enabled(self, table_item) -> None:
        if table_item.column() != 0:
            return
        item = self.items.get(table_item.data(Qt.ItemDataRole.UserRole))
        if not item:
            return
        enabled = table_item.checkState() == Qt.CheckState.Checked
        if item.enabled != enabled:
            item.enabled = enabled
            self.database.save_one_off_expense(item)
            set_row_muted(self.table, table_item.row(), not enabled)
            self.changed.emit()

    def load_row(self, row: int, column: int) -> None:
        item_id = self.table.item(row, 0).data(256)
        item = self.items.get(item_id)
        if not item:
            return
        self.selected_id = item.id
        self.name.setText(item.name)
        self.category.setCurrentText(item.category)
        self.amount.setValue(item.amount)
        _set_date(self.due_date, item.due_date)
        set_editor_mode(self.save_button, self.delete_button, True, "one-off")
        self.editor_status.mark_editing()
        _set_date(self.due_date, item.due_date)
