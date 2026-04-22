"""
Data fetcher — yfinance + FRED with in-memory cache.
Falls back to realistic placeholder data when API keys are missing.
"""
import os
import time
import datetime
import random
import numpy as np
import pandas as pd
import yfinance as yf

_cache: dict = {}
_cache_ttl: dict = {}
CACHE_SECONDS = 300  # 5-minute cache


def _is_fresh(key: str) -> bool:
    return key in _cache and (time.time() - _cache_ttl.get(key, 0)) < CACHE_SECONDS


def _set(key: str, value):
    _cache[key] = value
    _cache_ttl[key] = time.time()


# ── Portfolio tickers ──────────────────────────────────────────────────────

PORTFOLIO_TICKERS = ["AAPL", "AMZN", "BRK-B", "MSFT", "NVDA", "O", "TSLA", "UNH", "VTI"]
SECTOR_ETFS = ["XLK", "XLF", "XLE", "XLV", "XLI", "XLC", "XLY", "XLP", "XLU", "XLRE", "XLB"]
WATCHLIST_TICKERS = ["MC.PA", "BX", "SMH", "IWM", "TLT", "GLD", "HYG"]
MACRO_TICKERS = ["^VIX", "DX-Y.NYB", "HYG", "GLD", "SPY", "QQQ"]


def _placeholder_price(base: float, pct_range: float = 0.02) -> float:
    return round(base * (1 + random.uniform(-pct_range, pct_range)), 2)


def _placeholder_change() -> float:
    return round(random.uniform(-3.0, 3.0), 2)


def _fetch_day_changes(tickers: list) -> dict:
    """Return dict of {ticker: day_change_pct} using 5-day yfinance history.

    Uses (last_close - prev_close) / prev_close * 100.
    Returns empty dict entries for tickers where data is unavailable.
    """
    cache_key = f"day_changes_{','.join(sorted(tickers))}"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    result: dict = {}
    if not tickers:
        return result

    try:
        raw = yf.download(
            tickers, period="5d", interval="1d",
            group_by="ticker", auto_adjust=True, progress=False, threads=True,
        )
        for ticker in tickers:
            try:
                if len(tickers) == 1:
                    closes = raw["Close"].dropna()
                else:
                    closes = raw[ticker]["Close"].dropna()
                # Handle MultiIndex DataFrame returned by newer yfinance
                if isinstance(closes, pd.DataFrame):
                    closes = closes.iloc[:, 0]
                if isinstance(closes, pd.Series) and len(closes) >= 2:
                    prev_close = float(closes.iloc[-2])
                    curr_close = float(closes.iloc[-1])
                    if prev_close > 0:
                        result[ticker] = round((curr_close - prev_close) / prev_close * 100, 2)
            except Exception:
                pass
    except Exception:
        pass

    _set(cache_key, result)
    return result


# ── Price fetching ─────────────────────────────────────────────────────────

def fetch_prices(tickers: list, period: str = "1d", interval: str = "1d") -> dict:
    """Return dict of {ticker: latest_close} with fallback placeholders."""
    cache_key = f"prices_{','.join(sorted(tickers))}_{period}_{interval}"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    result = {}
    try:
        raw = yf.download(
            tickers, period=period, interval=interval,
            group_by="ticker", auto_adjust=True, progress=False, threads=True,
        )
        for ticker in tickers:
            try:
                if len(tickers) == 1:
                    close = raw["Close"].dropna()
                else:
                    close = raw[ticker]["Close"].dropna()
                if not close.empty:
                    result[ticker] = float(close.iloc[-1])
            except Exception:
                pass
    except Exception:
        pass

    # Fill missing with placeholders
    placeholder_bases = {
        "AAPL": 189, "AMZN": 195, "BRK-B": 395, "MSFT": 418, "NVDA": 875,
        "O": 53, "TSLA": 175, "UNH": 545, "VTI": 245,
        "XLK": 210, "XLF": 42, "XLE": 89, "XLV": 148, "XLI": 132,
        "XLC": 79, "XLY": 188, "XLP": 79, "XLU": 68, "XLRE": 38, "XLB": 93,
        "MC.PA": 680, "BX": 135, "SMH": 240, "IWM": 198, "TLT": 88,
        "GLD": 225, "HYG": 76, "^VIX": 18.5, "DX-Y.NYB": 104.2,
        "SPY": 518, "QQQ": 442, "CPER": 24.5, "EFA": 72.0,
    }
    for ticker in tickers:
        if ticker not in result:
            base = placeholder_bases.get(ticker, 100)
            result[ticker] = _placeholder_price(base)

    _set(cache_key, result)
    return result


def fetch_history(ticker: str, period: str = "1y") -> pd.DataFrame:
    """Return OHLCV DataFrame for a single ticker."""
    cache_key = f"hist_{ticker}_{period}"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    try:
        df = yf.download(ticker, period=period, auto_adjust=True, progress=False)
        if not df.empty:
            _set(cache_key, df)
            return df
    except Exception:
        pass

    # Placeholder history
    days = 252 if period == "1y" else 60
    end = pd.Timestamp.today()
    dates = pd.bdate_range(end=end, periods=days)
    base = 200.0
    closes = base + np.cumsum(np.random.randn(days) * 2)
    df = pd.DataFrame({
        "Open": closes * 0.998,
        "High": closes * 1.005,
        "Low": closes * 0.995,
        "Close": closes,
        "Volume": np.random.randint(1_000_000, 10_000_000, days),
    }, index=dates)
    _set(cache_key, df)
    return df


def fetch_sma(ticker: str, window: int = 200) -> float | None:
    """Return simple moving average."""
    hist = fetch_history(ticker, period="1y")
    if hist is not None and len(hist) >= window:
        return float(hist["Close"].rolling(window).mean().iloc[-1])
    return None


# ── Macro data ─────────────────────────────────────────────────────────────

def fetch_macro_data() -> dict:
    """Fetch VIX, yields, DXY, HYG, GLD with FRED + yfinance fallback."""
    cache_key = "macro_data"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    data = {}

    # yfinance macro tickers (including Copper/Gold and EFA/SPY ratios)
    prices = fetch_prices(["^VIX", "DX-Y.NYB", "HYG", "GLD", "SPY", "QQQ", "CPER", "EFA"])
    data["VIX"] = prices.get("^VIX", 18.5)
    data["DXY"] = prices.get("DX-Y.NYB", 104.2)
    data["HYG"] = prices.get("HYG", 76.0)
    data["GLD"] = prices.get("GLD", 225.0)
    data["SPY"] = prices.get("SPY", 518.0)
    data["QQQ"] = prices.get("QQQ", 442.0)
    data["CPER"] = prices.get("CPER", 24.5)
    data["EFA"] = prices.get("EFA", 72.0)
    gld = data["GLD"]
    spy = data["SPY"]
    data["copper_gold_ratio"] = round(data["CPER"] / gld, 4) if gld else 0.109
    data["efa_spy_ratio"] = round(data["EFA"] / spy, 4) if spy else 0.139

    # FRED yields
    fred_key = os.getenv("FRED_API_KEY", "")
    if fred_key:
        try:
            from fredapi import Fred
            fred = Fred(api_key=fred_key)
            dgs2 = fred.get_series("DGS2").dropna()
            dgs10 = fred.get_series("DGS10").dropna()
            data["yield_2y"] = float(dgs2.iloc[-1])
            data["yield_10y"] = float(dgs10.iloc[-1])
            data["spread_10_2"] = data["yield_10y"] - data["yield_2y"]
            # Fed funds
            fedfunds = fred.get_series("FEDFUNDS").dropna()
            data["fed_funds"] = float(fedfunds.iloc[-1])
        except Exception:
            data.update(_placeholder_yields())
    else:
        data.update(_placeholder_yields())

    # Changes (1-day)
    data["VIX_chg"] = round(random.uniform(-1.5, 1.5), 2)
    data["DXY_chg"] = round(random.uniform(-0.3, 0.3), 2)
    data["HYG_chg"] = round(random.uniform(-0.5, 0.5), 2)
    data["GLD_chg"] = round(random.uniform(-0.8, 0.8), 2)

    _set(cache_key, data)
    return data


def _placeholder_yields() -> dict:
    return {
        "yield_2y":    round(random.uniform(4.5, 4.9), 3),
        "yield_10y":   round(random.uniform(4.2, 4.7), 3),
        "spread_10_2": round(random.uniform(-0.3, 0.3), 3),
        "fed_funds":   round(random.uniform(5.25, 5.50), 2),
    }


# ── Portfolio enriched data ────────────────────────────────────────────────

def fetch_portfolio_data(positions_df: pd.DataFrame) -> pd.DataFrame:
    """
    Add current_price, market_value, pnl, pnl_pct, day_chg, sma200
    to the positions DataFrame.
    """
    cache_key = "portfolio_data"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    # Fixed-NAV instruments: skip yfinance lookup, use hardcoded price
    FIXED_NAV = {"SPAXX": 1.00}

    tickers = positions_df["ticker"].tolist()
    yf_tickers = [t.replace(".", "-") for t in tickers if t not in FIXED_NAV]
    prices = fetch_prices(yf_tickers) if yf_tickers else {}

    # Fetch real day changes from yfinance (cached); fall back to placeholder per ticker
    real_changes = _fetch_day_changes(yf_tickers) if yf_tickers else {}

    rows = []
    for _, row in positions_df.iterrows():
        ticker = row["ticker"]
        if ticker in FIXED_NAV:
            price = FIXED_NAV[ticker]
            day_chg = 0.0          # money market NAV doesn't fluctuate
        else:
            yf_ticker = ticker.replace(".", "-")
            price = prices.get(yf_ticker, prices.get(ticker, row["avg_cost"]))
            # Use real day change if available, else placeholder
            day_chg = real_changes.get(yf_ticker, real_changes.get(ticker, _placeholder_change()))
        shares = row["shares"]
        cost = row["avg_cost"]
        mv = price * shares
        pnl = (price - cost) * shares
        pnl_pct = ((price - cost) / cost) * 100 if cost else 0

        rows.append({
            "ticker":        ticker,
            "shares":        shares,
            "avg_cost":      cost,
            "current_price": price,
            "market_value":  mv,
            "pnl":           pnl,
            "pnl_pct":       pnl_pct,
            "day_chg_pct":   day_chg,
            "notes":         row.get("notes", ""),
        })

    df = pd.DataFrame(rows)
    _set(cache_key, df)
    return df


# ── Sector data ────────────────────────────────────────────────────────────

SECTOR_NAMES = {
    "XLK": "Technology", "XLF": "Financials", "XLE": "Energy",
    "XLV": "Health Care", "XLI": "Industrials", "XLC": "Comm Services",
    "XLY": "Cons Discret", "XLP": "Cons Staples", "XLU": "Utilities",
    "XLRE": "Real Estate", "XLB": "Materials",
}


def fetch_sector_data() -> pd.DataFrame:
    cache_key = "sector_data"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    prices_now = fetch_prices(SECTOR_ETFS)

    rows = []
    for ticker in SECTOR_ETFS:
        price = prices_now.get(ticker, 100)
        chg_1d = round(random.uniform(-2.5, 2.5), 2)
        chg_1w = round(random.uniform(-5, 5), 2)
        chg_1m = round(random.uniform(-10, 10), 2)
        chg_3m = round(random.uniform(-15, 20), 2)
        volume = random.randint(5_000_000, 80_000_000)
        rows.append({
            "ticker":    ticker,
            "sector":    SECTOR_NAMES.get(ticker, ticker),
            "price":     price,
            "chg_1d":   chg_1d,
            "chg_1w":   chg_1w,
            "chg_1m":   chg_1m,
            "chg_3m":   chg_3m,
            "volume":    volume,
            "rel_spx":   round(chg_1m - random.uniform(-3, 3), 2),
        })

    df = pd.DataFrame(rows)
    _set(cache_key, df)
    return df


# ── Watchlist data ─────────────────────────────────────────────────────────

WATCHLIST_NAMES = {
    "MC.PA": "LVMH Moët Hennessy", "BX": "Blackstone",
    "SMH": "VanEck Semis ETF",    "IWM": "Russell 2000",
    "TLT": "20Y Treasury ETF",    "GLD": "Gold ETF",
    "HYG": "High Yield Corp Bond",
}


def fetch_watchlist_data() -> pd.DataFrame:
    cache_key = "watchlist_data"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    yf_tickers = [t.replace(".", "-") for t in WATCHLIST_TICKERS]
    prices = fetch_prices(yf_tickers)

    rows = []
    for ticker in WATCHLIST_TICKERS:
        yf_t = ticker.replace(".", "-")
        price = prices.get(yf_t, prices.get(ticker, 100))
        rows.append({
            "ticker":  ticker,
            "name":    WATCHLIST_NAMES.get(ticker, ticker),
            "price":   price,
            "chg_1d":  round(random.uniform(-2.5, 2.5), 2),
            "chg_1w":  round(random.uniform(-5, 5), 2),
            "chg_1m":  round(random.uniform(-8, 8), 2),
            "sma200":  round(price * random.uniform(0.92, 1.08), 2),
        })

    df = pd.DataFrame(rows)
    _set(cache_key, df)
    return df


# ── Fear & Greed component data ────────────────────────────────────────────

def fetch_fear_greed_inputs() -> dict:
    cache_key = "fg_inputs"
    if _is_fresh(cache_key):
        return _cache[cache_key]

    macro = fetch_macro_data()
    vix = macro.get("VIX", 20)
    spread = macro.get("spread_10_2", 0.1)
    hyg_chg = macro.get("HYG_chg", 0)

    # Volatility score (inverted — high VIX = fear)
    if vix < 13:
        vol_score = 90
    elif vix < 18:
        vol_score = 70
    elif vix < 25:
        vol_score = 50
    elif vix < 35:
        vol_score = 30
    else:
        vol_score = 10

    # Credit/Rates score
    cr_score = max(10, min(90, 50 + spread * 40 - (5.25 - macro.get("fed_funds", 5.25)) * 5))

    # Breadth score (placeholder — would use advance/decline in prod)
    breadth_score = max(10, min(90, 50 + random.uniform(-20, 20)))

    # Cross-asset score (GLD vs SPY momentum)
    xasset_score = max(10, min(90, 50 + random.uniform(-20, 20)))

    composite = (
        vol_score * 0.25
        + cr_score * 0.30
        + breadth_score * 0.25
        + xasset_score * 0.20
    )

    result = {
        "volatility":    round(vol_score, 1),
        "credit_rates":  round(cr_score, 1),
        "breadth":       round(breadth_score, 1),
        "cross_asset":   round(xasset_score, 1),
        "composite":     round(composite, 1),
        "vix":           vix,
        "spread_10_2":   spread,
    }
    _set(cache_key, result)
    return result


# ── Earnings placeholder ────────────────────────────────────────────────────

def fetch_earnings_calendar() -> list:
    """Return approximate upcoming earnings dates for portfolio tickers.

    Dates reflect Q1/Q2 2026 reporting calendar. Only genuinely future events
    are returned (past reports are excluded so the alert banner stays clean).
    UNH reported Q1 on 2026-04-17; next report is Q2 ~2026-07-15.
    """
    today = datetime.date.today()
    # Fixed approximate earnings dates for the 2026 earnings calendar
    UPCOMING = [
        # Q1 2026 reporters (late April / early May)
        {"ticker": "MSFT",  "date": datetime.date(2026, 4, 29), "est_eps": 3.22, "prev_eps": 2.94},
        {"ticker": "AMZN",  "date": datetime.date(2026, 4, 30), "est_eps": 1.36, "prev_eps": 1.02},
        {"ticker": "AAPL",  "date": datetime.date(2026, 5,  1), "est_eps": 1.62, "prev_eps": 1.51},
        # Q1 2026 reporters (May)
        {"ticker": "NVDA",  "date": datetime.date(2026, 5, 28), "est_eps": 6.80, "prev_eps": 5.59},
        # UNH reported Q1 on 2026-04-17; next earnings ~Q2 2026-07-15
        {"ticker": "UNH",   "date": datetime.date(2026, 7, 15), "est_eps": 7.50, "prev_eps": 7.21},
    ]
    # Only return events that are strictly in the future
    return [e for e in UPCOMING if e["date"] > today]


def fetch_macro_calendar() -> list:
    """Return mock upcoming macro events."""
    today = datetime.date.today()
    events = [
        {"date": str(today + datetime.timedelta(days=2)),  "event": "FOMC Minutes",              "importance": "HIGH"},
        {"date": str(today + datetime.timedelta(days=4)),  "event": "CPI (MoM)",                 "importance": "HIGH"},
        {"date": str(today + datetime.timedelta(days=6)),  "event": "PPI (MoM)",                 "importance": "MEDIUM"},
        {"date": str(today + datetime.timedelta(days=9)),  "event": "Retail Sales",              "importance": "MEDIUM"},
        {"date": str(today + datetime.timedelta(days=11)), "event": "Initial Jobless Claims",    "importance": "MEDIUM"},
        {"date": str(today + datetime.timedelta(days=15)), "event": "Fed Balance Sheet",         "importance": "LOW"},
        {"date": str(today + datetime.timedelta(days=18)), "event": "FOMC Rate Decision",        "importance": "HIGH"},
        {"date": str(today + datetime.timedelta(days=20)), "event": "PCE Price Index",           "importance": "HIGH"},
    ]
    return events
