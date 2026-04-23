"""
Sector-specific metric dispatch — routes to the right metric set by sector.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def _safe(val) -> Optional[float]:
    try:
        return float(val) if val is not None else None
    except Exception:
        return None


def compute_sector_specific_metrics(ticker: str) -> dict:
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}
        sector = info.get("sector", "")
        dispatch = {
            "Real Estate": _reit_metrics,
            "Financial Services": _financial_metrics,
            "Technology": _tech_metrics,
            "Healthcare": _healthcare_metrics,
            "Consumer Cyclical": _consumer_metrics,
            "Consumer Defensive": _consumer_metrics,
            "Energy": _energy_metrics,
        }
        fn = dispatch.get(sector, _default_metrics)
        return fn(info)
    except Exception as e:
        logger.warning("compute_sector_specific_metrics(%s): %s", ticker, e)
        return {}


def _reit_metrics(info: dict) -> dict:
    # FFO approximation: net income + depreciation
    net_income = _safe(info.get("netIncomeToCommon"))
    ebitda = _safe(info.get("ebitda"))
    depreciation = _safe(info.get("ebitda")) and _safe(info.get("operatingCashflow"))
    # Best approximation with yfinance data
    ffo_approx = None
    if net_income and ebitda:
        da_approx = ebitda * 0.3
        ffo_approx = net_income + da_approx

    shares = _safe(info.get("sharesOutstanding")) or 1
    price = _safe(info.get("currentPrice"))
    ffo_per_share = (ffo_approx / shares) if ffo_approx else None
    price_to_ffo = (price / ffo_per_share) if (price and ffo_per_share and ffo_per_share > 0) else None

    return {
        "sector": "Real Estate (REIT)",
        "ffo_approximation": ffo_approx,
        "ffo_per_share": ffo_per_share,
        "price_to_ffo": price_to_ffo,
        "dividend_yield": _safe(info.get("dividendYield")),
        "note": "FFO is approximated; use reported FFO from earnings releases for precision",
    }


def _financial_metrics(info: dict) -> dict:
    # NIM and efficiency ratio approximations
    return {
        "sector": "Financial Services",
        "return_on_equity": _safe(info.get("returnOnEquity")),
        "return_on_assets": _safe(info.get("returnOnAssets")),
        "price_to_book": _safe(info.get("priceToBook")),
        "debt_to_equity": _safe(info.get("debtToEquity")),
        "note": "NIM and efficiency ratio require segment-level data not available via yfinance",
    }


def _tech_metrics(info: dict) -> dict:
    revenue = _safe(info.get("totalRevenue")) or 1
    rd = None
    gross_margin = _safe(info.get("grossMargins"))
    try:
        import yfinance as yf
        fin = yf.Ticker(info.get("symbol", "")).financials
        if fin is not None and not fin.empty:
            for name in ["Research Development", "Research And Development"]:
                if name in fin.index:
                    rd = abs(_safe(fin.loc[name].iloc[0]) or 0)
                    break
    except Exception:
        pass
    rd_pct = (rd / revenue) if (rd and revenue > 0) else None
    return {
        "sector": "Technology",
        "rd_pct_of_revenue": rd_pct,
        "gross_margin": gross_margin,
        "revenue_growth_yoy": _safe(info.get("revenueGrowth")),
        "rule_of_40": (
            ((_safe(info.get("revenueGrowth")) or 0) * 100 + (_safe(info.get("operatingMargins")) or 0) * 100)
        ),
    }


def _healthcare_metrics(info: dict) -> dict:
    revenue = _safe(info.get("totalRevenue")) or 1
    rd = None
    try:
        import yfinance as yf
        fin = yf.Ticker(info.get("symbol", "")).financials
        if fin is not None and not fin.empty:
            for name in ["Research Development", "Research And Development"]:
                if name in fin.index:
                    rd = abs(_safe(fin.loc[name].iloc[0]) or 0)
                    break
    except Exception:
        pass
    rd_pct = (rd / revenue) if (rd and revenue > 0) else None
    return {
        "sector": "Healthcare",
        "rd_pct_of_revenue": rd_pct,
        "gross_margin": _safe(info.get("grossMargins")),
        "operating_margin": _safe(info.get("operatingMargins")),
    }


def _consumer_metrics(info: dict) -> dict:
    revenue = _safe(info.get("totalRevenue")) or 1
    inventory = _safe(info.get("inventory"))
    cogs = None
    try:
        import yfinance as yf
        fin = yf.Ticker(info.get("symbol", "")).financials
        if fin is not None and not fin.empty:
            for name in ["Cost Of Revenue", "Cost Of Goods Sold"]:
                if name in fin.index:
                    cogs = abs(_safe(fin.loc[name].iloc[0]) or 0)
                    break
    except Exception:
        pass
    inventory_turns = (cogs / inventory) if (cogs and inventory and inventory > 0) else None
    return {
        "sector": "Consumer",
        "inventory_turns": inventory_turns,
        "gross_margin": _safe(info.get("grossMargins")),
        "revenue_growth_yoy": _safe(info.get("revenueGrowth")),
    }


def _energy_metrics(info: dict) -> dict:
    return {
        "sector": "Energy",
        "operating_margin": _safe(info.get("operatingMargins")),
        "return_on_capital": _safe(info.get("returnOnAssets")),
        "debt_to_equity": _safe(info.get("debtToEquity")),
        "dividend_yield": _safe(info.get("dividendYield")),
    }


def _default_metrics(info: dict) -> dict:
    return {}
