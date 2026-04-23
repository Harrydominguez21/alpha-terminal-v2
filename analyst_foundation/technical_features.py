"""
Technical features computed from OHLCV data.
"""
import logging
import numpy as np
import pandas as pd
from typing import Optional

logger = logging.getLogger(__name__)


def _rsi(prices: pd.Series, period: int = 14) -> Optional[float]:
    if len(prices) < period + 1:
        return None
    delta = prices.diff().dropna()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(period).mean().iloc[-1]
    avg_loss = loss.rolling(period).mean().iloc[-1]
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - 100 / (1 + rs))


def _atr(ohlc: pd.DataFrame, period: int = 14) -> Optional[float]:
    if len(ohlc) < period + 1:
        return None
    high = ohlc["High"]
    low = ohlc["Low"]
    close = ohlc["Close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return float(tr.rolling(period).mean().iloc[-1])


def compute_all_technical_features(ticker: str, ohlc: pd.DataFrame) -> dict:
    result = {
        "price_vs_20sma": None,
        "price_vs_50sma": None,
        "price_vs_200sma": None,
        "rsi_14": None,
        "relative_strength_vs_spy": None,
        "volume_vs_20d_avg": None,
        "momentum_persistence_63d": None,
        "distance_from_52w_high": None,
        "distance_from_52w_low": None,
        "atr_14": None,
        "bollinger_position": None,
        # Not implemented
        "breadth_advance_decline": None,
        "pct_stocks_above_200sma": None,
    }

    if ohlc is None or ohlc.empty or "Close" not in ohlc.columns:
        return result

    try:
        close = ohlc["Close"]
        price = float(close.iloc[-1])

        if len(close) >= 20:
            sma20 = float(close.rolling(20).mean().iloc[-1])
            result["price_vs_20sma"] = price / sma20 if sma20 > 0 else None

        if len(close) >= 50:
            sma50 = float(close.rolling(50).mean().iloc[-1])
            result["price_vs_50sma"] = price / sma50 if sma50 > 0 else None

        if len(close) >= 200:
            sma200 = float(close.rolling(200).mean().iloc[-1])
            result["price_vs_200sma"] = price / sma200 if sma200 > 0 else None

        result["rsi_14"] = _rsi(close)

        # Relative strength vs SPY
        try:
            import yfinance as yf
            spy_hist = yf.download("SPY", period="6mo", progress=False, auto_adjust=True)
            if not spy_hist.empty:
                spy_close = spy_hist["Close"]
                # Align on common dates
                combined = pd.concat([close, spy_close], axis=1, join="inner")
                combined.columns = ["ticker", "spy"]
                combined = combined.dropna()
                if len(combined) >= 63:
                    t_ret = float(combined["ticker"].iloc[-1] / combined["ticker"].iloc[-64] - 1)
                    s_ret = float(combined["spy"].iloc[-1] / combined["spy"].iloc[-64] - 1)
                    result["relative_strength_vs_spy"] = t_ret - s_ret
        except Exception:
            pass

        # Volume vs 20d avg
        if "Volume" in ohlc.columns and len(ohlc) >= 20:
            vol = ohlc["Volume"]
            avg_vol = float(vol.rolling(20).mean().iloc[-1])
            cur_vol = float(vol.iloc[-1])
            if avg_vol > 0:
                result["volume_vs_20d_avg"] = cur_vol / avg_vol

        # Momentum persistence
        if len(close) >= 63:
            returns_63 = close.pct_change().dropna().iloc[-63:]
            result["momentum_persistence_63d"] = float((returns_63 > 0).mean())

        # 52-week high/low
        if len(close) >= 252:
            window = close.iloc[-252:]
        elif len(close) >= 20:
            window = close
        else:
            window = close
        high_52w = float(window.max())
        low_52w = float(window.min())
        result["distance_from_52w_high"] = (price - high_52w) / high_52w if high_52w > 0 else None
        result["distance_from_52w_low"] = (price - low_52w) / low_52w if low_52w > 0 else None

        # ATR
        result["atr_14"] = _atr(ohlc)

        # Bollinger position
        if len(close) >= 20:
            sma20 = close.rolling(20).mean().iloc[-1]
            std20 = close.rolling(20).std().iloc[-1]
            upper = sma20 + 2 * std20
            lower = sma20 - 2 * std20
            band_range = float(upper - lower)
            if band_range > 0:
                result["bollinger_position"] = float((price - lower) / band_range)

    except Exception as e:
        logger.warning("compute_all_technical_features(%s): %s", ticker, e)

    return result
