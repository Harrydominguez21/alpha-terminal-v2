"""
Basic fundamental ratios pulled from yfinance .info dict.
Returns None for unavailable fields — never crash.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def compute_basic_ratios(ticker: str) -> dict:
    result = {
        "forward_pe": None,
        "peg_ratio": None,
        "ev_ebitda": None,
        "price_to_book": None,
        "price_to_sales": None,
        "fcf_yield": None,
        "dividend_yield": None,
        "revenue_growth_yoy": None,
        "gross_margin_trend": None,
    }
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}

        result["forward_pe"] = _safe(info.get("forwardPE"))
        result["peg_ratio"] = _safe(info.get("pegRatio"))
        result["ev_ebitda"] = _safe(info.get("enterpriseToEbitda"))
        result["price_to_book"] = _safe(info.get("priceToBook"))
        result["price_to_sales"] = _safe(info.get("priceToSalesTrailing12Months"))
        result["dividend_yield"] = _safe(info.get("dividendYield"))
        result["revenue_growth_yoy"] = _safe(info.get("revenueGrowth"))
        result["gross_margin_trend"] = _safe(info.get("grossMargins"))

        fcf = info.get("freeCashflow")
        mc = info.get("marketCap")
        if fcf is not None and mc and mc > 0:
            result["fcf_yield"] = float(fcf) / float(mc)

    except Exception as e:
        logger.warning("compute_basic_ratios(%s): %s", ticker, e)
    return result


def _safe(val) -> Optional[float]:
    try:
        if val is None:
            return None
        return float(val)
    except Exception:
        return None
