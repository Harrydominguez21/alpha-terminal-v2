"""
Data source fetchers for the quality layer.
All functions return None on failure — never crash.
"""
import os
import logging
import datetime
import requests
import pandas as pd

logger = logging.getLogger(__name__)

_EDGAR_UA = "AlphaTerminal harrydominguez21@gmail.com"


def fetch_yfinance(ticker: str, date: datetime.date) -> float | None:
    """Fetch closing price from yfinance for a given ticker and date."""
    try:
        import yfinance as yf
        start = date - datetime.timedelta(days=5)
        end = date + datetime.timedelta(days=1)
        df = yf.download(ticker, start=start.isoformat(), end=end.isoformat(),
                         progress=False, auto_adjust=True)
        if df.empty:
            return None
        # Find the closest row on or before date
        df.index = pd.to_datetime(df.index).date
        matching = df[df.index <= date]
        if matching.empty:
            return None
        return float(matching["Close"].iloc[-1])
    except Exception as e:
        logger.warning("fetch_yfinance(%s, %s): %s", ticker, date, e)
        return None


def fetch_stooq(ticker: str, date: datetime.date) -> float | None:
    """Fetch closing price from Stooq via pandas_datareader."""
    try:
        import pandas_datareader.data as web
        start = date - datetime.timedelta(days=5)
        end = date + datetime.timedelta(days=1)
        df = web.DataReader(ticker, "stooq", start, end)
        if df is None or df.empty:
            return None
        df.index = pd.to_datetime(df.index).date
        matching = df[df.index <= date]
        if matching.empty:
            return None
        return float(matching["Close"].iloc[0])  # stooq returns newest first
    except Exception as e:
        logger.warning("fetch_stooq(%s, %s): %s", ticker, date, e)
        return None


def fetch_alpha_vantage_price(ticker: str, date: datetime.date) -> float | None:
    """Fetch daily closing price from Alpha Vantage TIME_SERIES_DAILY."""
    try:
        api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "")
        if not api_key:
            return None
        from alpha_vantage.timeseries import TimeSeries
        ts = TimeSeries(key=api_key, output_format="pandas")
        df, _ = ts.get_daily(symbol=ticker, outputsize="compact")
        if df is None or df.empty:
            return None
        df.index = pd.to_datetime(df.index).date
        matching = df[df.index <= date]
        if matching.empty:
            return None
        close_col = [c for c in df.columns if "close" in c.lower()]
        if not close_col:
            return None
        return float(matching[close_col[0]].iloc[0])
    except Exception as e:
        logger.warning("fetch_alpha_vantage_price(%s, %s): %s", ticker, date, e)
        return None


def fetch_edgar_filings(ticker: str) -> dict | None:
    """
    Fetch company facts JSON from SEC EDGAR for the given ticker.
    Resolves ticker → CIK via the EDGAR company tickers endpoint.
    """
    try:
        headers = {"User-Agent": _EDGAR_UA}
        # Get CIK from ticker
        tickers_url = "https://data.sec.edgar.gov/submissions/companyfacts"
        cik_url = "https://data.sec.edgar.gov/submissions/CIK{cik}.json"

        # Use EDGAR company_tickers.json to look up CIK
        resp = requests.get(
            "https://data.sec.edgar.gov/files/company_tickers.json",
            headers=headers, timeout=10,
        )
        if resp.status_code != 200:
            return None
        companies = resp.json()
        cik = None
        for _, v in companies.items():
            if v.get("ticker", "").upper() == ticker.upper():
                cik = str(v["cik_str"]).zfill(10)
                break
        if cik is None:
            return None

        facts_url = f"https://data.sec.edgar.gov/api/xbrl/companyfacts/CIK{cik}.json"
        facts_resp = requests.get(facts_url, headers=headers, timeout=15)
        if facts_resp.status_code != 200:
            return None
        return facts_resp.json()
    except Exception as e:
        logger.warning("fetch_edgar_filings(%s): %s", ticker, e)
        return None
