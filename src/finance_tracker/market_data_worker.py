from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

from .market_data import fetch_market_data


class MarketDataWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, ticker: str, history_years: int) -> None:
        super().__init__()
        self.ticker = ticker
        self.history_years = history_years

    @Slot()
    def run(self) -> None:
        try:
            result = fetch_market_data(self.ticker, self.history_years)
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.finished.emit(result)
