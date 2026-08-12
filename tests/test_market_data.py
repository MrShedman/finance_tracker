from datetime import date

import pandas as pd
import pytest

from finance_tracker.market_data import (
    MarketDataError,
    annualised_volatility,
    compound_annual_growth,
    fetch_market_data,
)
from finance_tracker.models import StockPrice


class FakeTicker:
    def __init__(self, symbol, histories, currencies):
        self.ticker = symbol
        self._histories = histories
        self._currencies = currencies

    def history(self, **kwargs):
        kind = "intraday" if kwargs.get("interval") == "1m" else "daily"
        return self._histories[(self.ticker, kind)]

    def get_history_metadata(self):
        return {"currency": self._currencies[self.ticker]}


class FakeYFinance:
    def __init__(self, histories, currencies):
        self.histories = histories
        self.currencies = currencies

    def Ticker(self, symbol):
        return FakeTicker(symbol, self.histories, self.currencies)


def frame(dates, closes):
    return pd.DataFrame({"Close": closes}, index=pd.to_datetime(dates, utc=True))


def test_fetch_market_data_converts_usd_history_and_current_price_to_gbp():
    histories = {
        ("ACME", "daily"): frame(
            ["2026-08-07", "2026-08-10", "2026-08-11"],
            [100.0, 110.0, 105.0],
        ),
        ("ACME", "intraday"): frame(["2026-08-12 15:00"], [108.0]),
        ("USDGBP=X", "daily"): frame(
            ["2026-08-07", "2026-08-10", "2026-08-11"],
            [0.75, 0.76, 0.77],
        ),
        ("USDGBP=X", "intraday"): frame(["2026-08-12 15:00"], [0.78]),
    }
    fake_yf = FakeYFinance(histories, {"ACME": "USD"})

    progress = []
    result = fetch_market_data(
        "acme",
        3,
        yf_module=fake_yf,
        today=date(2026, 8, 12),
        progress=progress.append,
    )

    assert result.ticker == "ACME"
    assert result.quote_currency == "USD"
    assert result.native_price == 108.0
    assert result.fx_rate_to_gbp == 0.78
    assert result.gbp_price == pytest.approx(84.24)
    assert [row.gbp_close for row in result.history] == pytest.approx(
        [75.0, 83.6, 80.85]
    )
    assert result.annual_volatility == pytest.approx(
        annualised_volatility([75.0, 83.6, 80.85])
    )
    assert result.historical_appreciation == pytest.approx(
        compound_annual_growth(result.history)
    )
    assert progress == [10, 38, 58, 82, 95]


def test_fetch_market_data_converts_london_pence_without_an_fx_request():
    histories = {
        ("ACME.L", "daily"): frame(
            ["2026-08-07", "2026-08-10", "2026-08-11"], [500, 510, 520]
        ),
        ("ACME.L", "intraday"): frame(["2026-08-12 15:00"], [525]),
    }
    fake_yf = FakeYFinance(histories, {"ACME.L": "GBp"})

    result = fetch_market_data(
        "ACME.L", 1, yf_module=fake_yf, today=date(2026, 8, 12)
    )

    assert result.gbp_price == pytest.approx(5.25)
    assert result.fx_rate_to_gbp == 0.01
    assert [row.gbp_close for row in result.history] == pytest.approx(
        [5.0, 5.1, 5.2]
    )


def test_compound_annual_growth_uses_elapsed_time_and_gbp_prices():
    history = [
        StockPrice("ACME", date(2024, 1, 1), 100, 80, 0.8),
        StockPrice("ACME", date(2025, 1, 1), 120, 88, 0.7333),
    ]

    assert compound_annual_growth(history) == pytest.approx(9.98, abs=0.02)


def test_compound_annual_growth_needs_two_distinct_dates():
    history = [StockPrice("ACME", date(2025, 1, 1), 100, 80, 0.8)]

    with pytest.raises(MarketDataError, match="Not enough"):
        compound_annual_growth(history)
