from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np

from .models import StockPrice


class MarketDataError(RuntimeError):
    pass


@dataclass(slots=True)
class MarketDataResult:
    ticker: str
    quote_currency: str
    price_date: date
    native_price: float
    fx_rate_to_gbp: float
    gbp_price: float
    annual_volatility: float
    historical_appreciation: float
    history_years: int
    history: list[StockPrice]


def annualised_volatility(prices: list[float]) -> float:
    clean = np.asarray([price for price in prices if price > 0], dtype=float)
    if clean.size < 3:
        raise MarketDataError("Not enough price history to calculate volatility.")
    log_returns = np.diff(np.log(clean))
    return float(np.std(log_returns, ddof=1) * math.sqrt(252) * 100)


def compound_annual_growth(history: list[StockPrice]) -> float:
    clean = [point for point in history if point.gbp_close > 0]
    if len(clean) < 2:
        raise MarketDataError("Not enough price history to calculate appreciation.")
    elapsed_days = (clean[-1].price_date - clean[0].price_date).days
    if elapsed_days <= 0:
        raise MarketDataError("Price history must cover more than one day.")
    growth = clean[-1].gbp_close / clean[0].gbp_close
    return (growth ** (365.25 / elapsed_days) - 1.0) * 100


def fetch_market_data(
    ticker: str,
    history_years: int = 3,
    *,
    yf_module: Any | None = None,
    today: date | None = None,
    progress: Callable[[int], None] | None = None,
) -> MarketDataResult:
    symbol = ticker.strip().upper()
    if not symbol:
        raise MarketDataError("Enter a stock ticker first.")
    if history_years not in {1, 3, 5}:
        raise MarketDataError("History must be 1, 3 or 5 years.")

    if yf_module is None:
        try:
            import yfinance as yf_module
        except ImportError as error:
            raise MarketDataError(
                "yfinance is not installed. Run: python -m pip install yfinance"
            ) from error

    end = (today or date.today()) + timedelta(days=1)
    start = end - timedelta(days=round(history_years * 365.25))
    if progress:
        progress(10)
    equity = yf_module.Ticker(symbol)
    daily = _history(equity, start=start, end=end, interval="1d")
    daily_points = _close_points(daily)
    if not daily_points:
        raise MarketDataError(f"No price history was found for {symbol}.")
    if progress:
        progress(38)

    currency = _quote_currency(equity)
    intraday = _history(equity, period="5d", interval="1m", prepost=False)
    current_points = _close_points(intraday) or daily_points
    price_date, native_price = current_points[-1]
    if progress:
        progress(58)

    currency_key = currency.upper()
    if currency == "GBp" or currency_key == "GBX":
        # Yahoo commonly reports London-listed shares in pence sterling (GBp).
        current_fx = 0.01
        historical_rates = [(point_date, 0.01) for point_date, _ in daily_points]
    elif currency_key == "GBP":
        current_fx = 1.0
        historical_rates = [(point_date, 1.0) for point_date, _ in daily_points]
    else:
        fx_symbol = f"{currency_key}GBP=X"
        fx = yf_module.Ticker(fx_symbol)
        fx_daily = _history(fx, start=start, end=end, interval="1d")
        historical_rates = _close_points(fx_daily)
        if not historical_rates:
            inverse = yf_module.Ticker(f"GBP{currency_key}=X")
            inverse_daily = _history(
                inverse, start=start, end=end, interval="1d"
            )
            inverse_rates = _close_points(inverse_daily)
            if not inverse_rates:
                raise MarketDataError(
                    f"Yahoo Finance has no {currency_key} to GBP exchange-rate history."
                )
            historical_rates = [
                (point_date, 1.0 / rate) for point_date, rate in inverse_rates
            ]
            inverse_intraday = _history(
                inverse, period="5d", interval="1m", prepost=False
            )
            current_points = _close_points(inverse_intraday) or inverse_rates
            current_fx = 1.0 / current_points[-1][1]
        else:
            fx_intraday = _history(fx, period="5d", interval="1m", prepost=False)
            fx_current_points = _close_points(fx_intraday) or historical_rates
            current_fx = fx_current_points[-1][1]
    if progress:
        progress(82)

    converted = _convert_history(symbol, daily_points, historical_rates)
    if progress:
        progress(95)
    return MarketDataResult(
        ticker=symbol,
        quote_currency=currency,
        price_date=price_date,
        native_price=native_price,
        fx_rate_to_gbp=current_fx,
        gbp_price=native_price * current_fx,
        annual_volatility=annualised_volatility(
            [price.gbp_close for price in converted]
        ),
        historical_appreciation=compound_annual_growth(converted),
        history_years=history_years,
        history=converted,
    )


def _history(ticker: Any, **kwargs: Any) -> Any:
    try:
        return ticker.history(
            auto_adjust=True,
            actions=False,
            timeout=10,
            **kwargs,
        )
    except Exception as error:
        symbol = getattr(ticker, "ticker", "ticker")
        raise MarketDataError(f"Could not download market data for {symbol}: {error}") from error


def _quote_currency(ticker: Any) -> str:
    metadata: dict[str, Any] = {}
    try:
        metadata = ticker.get_history_metadata() or {}
    except Exception:
        pass
    currency = metadata.get("currency")
    if not currency:
        try:
            currency = ticker.fast_info.get("currency")
        except Exception:
            currency = None
    if not currency:
        raise MarketDataError("Yahoo Finance did not report the stock currency.")
    return str(currency)


def _close_points(frame: Any) -> list[tuple[date, float]]:
    if frame is None or getattr(frame, "empty", True) or "Close" not in frame:
        return []
    points: dict[date, float] = {}
    for timestamp, value in frame["Close"].dropna().items():
        numeric = float(value)
        if numeric > 0:
            point_date = timestamp.date() if hasattr(timestamp, "date") else timestamp
            points[point_date] = numeric
    return sorted(points.items())


def _convert_history(
    ticker: str,
    prices: list[tuple[date, float]],
    rates: list[tuple[date, float]],
) -> list[StockPrice]:
    rate_dates = [point_date for point_date, _ in rates]
    rate_values = [rate for _, rate in rates]
    converted: list[StockPrice] = []
    for point_date, native_close in prices:
        index = bisect_right(rate_dates, point_date) - 1
        if index < 0:
            index = 0
        rate = rate_values[index]
        converted.append(
            StockPrice(
                ticker=ticker,
                price_date=point_date,
                native_close=native_close,
                gbp_close=native_close * rate,
                fx_rate_to_gbp=rate,
            )
        )
    return converted
