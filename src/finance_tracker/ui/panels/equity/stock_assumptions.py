from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ....database import Database
from ....market_data import MarketDataError, MarketDataResult, compound_annual_growth
from ....market_data_worker import MarketDataWorker
from ....models import StockAssumption
from ...charts import StockHistoryChart
from ...widgets import (
    ProgressButton,
    add_editor_status,
    button_row,
    date_edit,
    labelled,
    money_spin,
    qdate_to_date,
    signed_percent_spin,
    volatility_spin,
)
from .common import set_date


class StockAssumptionsSection(QWidget):
    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self._market_thread: QThread | None = None
        self._market_worker: MarketDataWorker | None = None
        stock = database.stock_assumption()

        self.company_name = QLineEdit(stock.company_name)
        self.ticker = QLineEdit(stock.ticker)
        self.ticker.setPlaceholderText("e.g. MSFT or TSCO.L")
        self.ticker.setMaximumWidth(170)
        self.history_years = QComboBox()
        for years in (1, 3, 5):
            self.history_years.addItem(
                f"{years} year" if years == 1 else f"{years} years", years
            )
        self.history_years.setCurrentIndex(
            max(0, self.history_years.findData(stock.history_years))
        )
        self.fetch_market_button = ProgressButton(
            "Fetch market data",
            running_text="Fetching",
            accessible_task="Market data download",
            minimum_width=165,
        )
        self.current_price = money_spin()
        self.current_price.setValue(stock.current_price)
        self.price_date = date_edit()
        set_date(self.price_date, stock.price_date)
        self.appreciation = signed_percent_spin()
        self.appreciation.setValue(stock.annual_appreciation)
        self.volatility = volatility_spin()
        self.volatility.setValue(stock.annual_volatility)

        cached_history = database.stock_price_history(stock.ticker)
        self.historical_appreciation = self._historical_appreciation(cached_history)
        self.historical_appreciation_label = QLabel("Historical CAGR —")
        self.historical_appreciation_label.setProperty("role", "fieldLabel")
        self.use_appreciation_button = QPushButton("Use in forecast")
        self.use_appreciation_button.setToolTip(
            "Copy historical GBP CAGR into the editable forecast assumption"
        )
        self._update_appreciation_button()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.addWidget(labelled("Company", self.company_name), 0, 0, 1, 2)
        form.addWidget(labelled("Yahoo ticker", self.ticker), 0, 2)
        form.addWidget(labelled("Price history", self.history_years), 0, 3)
        form.addWidget(
            self.fetch_market_button,
            0,
            4,
            alignment=Qt.AlignmentFlag.AlignBottom,
        )
        form.addWidget(labelled("Current price (GBP)", self.current_price), 1, 0)
        form.addWidget(labelled("Price as of", self.price_date), 1, 1)
        form.addWidget(labelled("Average appreciation", self.appreciation), 1, 2)
        form.addWidget(labelled("Annual volatility", self.volatility), 1, 3)
        layout.addLayout(form)

        controls, self.save_button, clear, delete = button_row(
            "Save stock assumption"
        )
        clear.hide()
        delete.hide()
        self.status = add_editor_status(
            controls,
            self.company_name,
            self.ticker,
            self.history_years,
            self.current_price,
            self.price_date,
            self.appreciation,
            self.volatility,
        )
        layout.addWidget(controls)

        market_status_row = QHBoxLayout()
        self.market_badge = QLabel()
        self.market_badge.setProperty("role", "badge")
        self._set_market_badge(stock)
        market_status_row.addWidget(self.market_badge)
        self.market_status = QLabel(self._saved_market_status(stock))
        self.market_status.setProperty("role", "muted")
        self.market_status.setWordWrap(True)
        market_status_row.addWidget(self.market_status, 1)
        layout.addLayout(market_status_row)

        self.history_chart = StockHistoryChart()
        self.history_chart.set_history(cached_history)
        layout.addWidget(self.history_chart)
        appreciation_row = QHBoxLayout()
        note = QLabel(
            "Historical appreciation is GBP CAGR; past performance is not "
            "indicative of future returns."
        )
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        appreciation_row.addWidget(note, 1)
        appreciation_row.addWidget(self.historical_appreciation_label)
        appreciation_row.addWidget(self.use_appreciation_button)
        layout.addLayout(appreciation_row)

        self.fetch_market_button.clicked.connect(self.fetch_market_data)
        self.save_button.clicked.connect(self.save)
        self.use_appreciation_button.clicked.connect(
            self.use_historical_appreciation
        )

    def save(self) -> None:
        if self.current_price.value() <= 0:
            QMessageBox.information(
                self, "Share price needed", "Enter the current company share price."
            )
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
                native_price=(
                    previous.native_price
                    if same_market_quote
                    else self.current_price.value()
                ),
                fx_rate_to_gbp=previous.fx_rate_to_gbp if same_market_quote else 1.0,
                history_years=int(self.history_years.currentData()),
            )
        )
        cached_history = self.database.stock_price_history(ticker)
        self.historical_appreciation = self._historical_appreciation(cached_history)
        self._update_appreciation_button()
        self.history_chart.set_history(cached_history)
        stock = self.database.stock_assumption()
        self.market_status.setText(self._saved_market_status(stock))
        self._set_market_badge(stock)
        self.status.mark_saved("Stock assumptions saved")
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
            f"Downloading {int(self.history_years.currentData())} years of "
            f"{ticker} prices and live GBP conversion…"
        )
        thread.start()

    def _market_data_finished(self, result: MarketDataResult) -> None:
        self.current_price.setValue(result.gbp_price)
        set_date(self.price_date, result.price_date)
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
        self.status.mark_saved("Market data saved")
        self.history_chart.set_history(result.history)
        self.changed.emit()

    def use_historical_appreciation(self) -> None:
        if self.historical_appreciation is not None:
            self.appreciation.setValue(self.historical_appreciation)
            self.save()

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
            elapsed = max(
                0,
                int(
                    (datetime.now() - datetime.fromisoformat(timestamp)).total_seconds()
                ),
            )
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
            if result.quote_currency == "GBp"
            or result.quote_currency.upper() == "GBX"
            else (
                "already quoted in GBP"
                if result.fx_rate_to_gbp == 1.0
                else f"live FX {result.fx_rate_to_gbp:.6f} GBP/{result.quote_currency}"
            )
        )
        return (
            f"{result.ticker}: {native} → £{result.gbp_price:,.2f} ({conversion}) · "
            f"{result.history_years}y GBP CAGR "
            f"{result.historical_appreciation:+.2f}% · volatility "
            f"{result.annual_volatility:.2f}% · as of {result.price_date:%d %b %Y}"
        )

    @staticmethod
    def _saved_market_status(stock: StockAssumption) -> str:
        if not stock.ticker:
            return (
                "Manual GBP price. Enter a ticker to retrieve the latest price "
                "and volatility."
            )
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
