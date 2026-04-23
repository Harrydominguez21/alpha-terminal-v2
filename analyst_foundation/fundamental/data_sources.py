"""
Fundamental data fetching — primary yfinance, supplement with AV OVERVIEW if needed.
Also provides fetch_edgar_company_facts.
"""
import os
import logging
import requests
from typing import Optional

logger = logging.getLogger(__name__)

_EDGAR_UA = "AlphaTerminal harrydominguez21@gmail.com"
_KEY_FIELDS = [
    "marketCap", "totalRevenue", "grossMargins", "operatingMargins",
    "forwardPE", "trailingPE", "priceToBook", "debtToEquity",
    "returnOnEquity", "returnOnAssets", "freeCashflow",
]


def fetch_fundamental_data(ticker: str) -> dict:
    """Primary: yfinance. If key fields missing, supplement from AV OVERVIEW."""
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}
    except Exception as e:
        logger.warning("fetch_fundamental_data yfinance(%s): %s", ticker, e)
        info = {}

    missing = [f for f in _KEY_FIELDS if info.get(f) is None]
    if missing and len(missing) > len(_KEY_FIELDS) // 2:
        try:
            av_data = _fetch_av_overview(ticker)
            if av_data:
                info = {**av_data, **{k: v for k, v in info.items() if v is not None}}
        except Exception as e:
            logger.warning("fetch_fundamental_data AV fallback(%s): %s", ticker, e)

    return info


def _fetch_av_overview(ticker: str) -> dict:
    """Alpha Vantage COMPANY_OVERVIEW endpoint."""
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "")
    if not api_key:
        return {}
    try:
        url = (
            f"https://www.alphavantage.co/query?function=OVERVIEW"
            f"&symbol={ticker}&apikey={api_key}"
        )
        resp = requests.get(url, timeout=10)
        data = resp.json()
        if "Symbol" not in data:
            return {}
        # Map AV keys to yfinance-compatible keys
        return {
            "marketCap": _safe_float(data.get("MarketCapitalization")),
            "totalRevenue": _safe_float(data.get("RevenueTTM")),
            "grossMargins": _safe_float(data.get("GrossProfitTTM")),
            "trailingPE": _safe_float(data.get("TrailingPE")),
            "forwardPE": _safe_float(data.get("ForwardPE")),
            "priceToBook": _safe_float(data.get("PriceToBookRatio")),
            "debtToEquity": _safe_float(data.get("DebtToEquityRatio")),
            "returnOnEquity": _safe_float(data.get("ReturnOnEquityTTM")),
            "returnOnAssets": _safe_float(data.get("ReturnOnAssetsTTM")),
            "dividendYield": _safe_float(data.get("DividendYield")),
            "sector": data.get("Sector", ""),
            "industry": data.get("Industry", ""),
        }
    except Exception as e:
        logger.warning("_fetch_av_overview(%s): %s", ticker, e)
        return {}


def _safe_float(val) -> Optional[float]:
    try:
        if val in (None, "None", "-", ""):
            return None
        return float(val)
    except Exception:
        return None


def fetch_edgar_company_facts(ticker: str) -> dict | None:
    """
    Fetch XBRL company facts from SEC EDGAR.
    Returns the facts JSON or None on failure.
    """
    try:
        # Resolve CIK
        resp = requests.get(
            "https://data.sec.edgar.gov/files/company_tickers.json",
            headers={"User-Agent": _EDGAR_UA},
            timeout=10,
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
        facts_resp = requests.get(
            facts_url, headers={"User-Agent": _EDGAR_UA}, timeout=15
        )
        if facts_resp.status_code != 200:
            return None
        return facts_resp.json()
    except Exception as e:
        logger.warning("fetch_edgar_company_facts(%s): %s", ticker, e)
        return None
