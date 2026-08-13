from __future__ import annotations

from PySide6.QtCore import Signal

from ....database import Database
from ...widgets import Card
from .espp import EsppSection
from .rsu import RsuSection
from .stock_assumptions import StockAssumptionsSection


class EquityPanel(Card):
    """Composes the three independent company-equity editors."""

    changed = Signal()

    def __init__(self, database: Database) -> None:
        super().__init__(
            "Company equity",
            "Fetch a ticker in its listing currency; the stored forecast price "
            "and volatility are converted to GBP.",
        )
        self.stock = StockAssumptionsSection(database)
        self.espp = EsppSection(database)
        self.rsu = RsuSection(database)
        self.body.addWidget(self.stock)
        self.body.addWidget(self.espp)
        self.body.addWidget(self.rsu)

        self.stock.changed.connect(self._stock_changed)
        self.espp.changed.connect(self.changed)
        self.rsu.changed.connect(self.changed)

    def _stock_changed(self) -> None:
        self.reload()
        self.changed.emit()

    def reload_people(self) -> None:
        self.espp.reload_people()
        self.rsu.reload_people()

    def reload(self) -> None:
        self.espp.reload()
        self.rsu.reload()

    def opening_espp_pots(self) -> dict[int, float]:
        return self.espp.opening_pots()

    def stop_market_fetch(self) -> bool:
        return self.stock.stop_market_fetch()
