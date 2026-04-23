"""
Valuation models: DCF, reverse DCF, comps, sum-of-parts.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def _safe(val) -> Optional[float]:
    try:
        return float(val) if val is not None else None
    except Exception:
        return None


def compute_dcf(ticker: str, assumptions: dict) -> dict:
    """
    Full DCF engine.
    assumptions: {revenue_growth_rates: [list], terminal_growth: float,
                  wacc: float, margin_assumptions: dict, years: int}
    Returns: {intrinsic_value, upside_pct, components}
    """
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}

        revenue = _safe(info.get("totalRevenue"))
        ebitda_margin = _safe(info.get("ebitdaMargins")) or 0.15
        shares = _safe(info.get("sharesOutstanding")) or 1
        net_debt = (_safe(info.get("totalDebt")) or 0) - (_safe(info.get("totalCash")) or 0)
        price = _safe(info.get("currentPrice"))

        if revenue is None or shares is None or shares == 0:
            return {"intrinsic_value": None, "upside_pct": None, "error": "missing_data"}

        growth_rates = assumptions.get("revenue_growth_rates", [0.10] * 5)
        terminal_growth = assumptions.get("terminal_growth", 0.03)
        wacc = assumptions.get("wacc", 0.10)
        years = len(growth_rates)

        # Project free cash flows
        fcfs = []
        rev = revenue
        for g in growth_rates:
            rev = rev * (1 + g)
            fcf = rev * ebitda_margin * 0.65  # rough: EBITDA * (1-tax) as FCF proxy
            fcfs.append(fcf)

        # Terminal value
        terminal_fcf = fcfs[-1] * (1 + terminal_growth)
        tv = terminal_fcf / (wacc - terminal_growth) if wacc > terminal_growth else 0

        # PV of FCFs + TV
        pv = 0.0
        for i, fcf in enumerate(fcfs):
            pv += fcf / (1 + wacc) ** (i + 1)
        pv += tv / (1 + wacc) ** years

        equity_value = pv - net_debt
        intrinsic = equity_value / shares if shares > 0 else None
        upside = (intrinsic / price - 1) if (intrinsic and price and price > 0) else None

        return {
            "intrinsic_value": round(intrinsic, 2) if intrinsic else None,
            "upside_pct": round(upside * 100, 1) if upside else None,
            "components": {
                "pv_fcfs": round(pv - tv / (1 + wacc) ** years, 0),
                "pv_terminal": round(tv / (1 + wacc) ** years, 0),
                "net_debt": round(net_debt, 0),
                "wacc": wacc,
                "terminal_growth": terminal_growth,
            },
        }
    except Exception as e:
        logger.warning("compute_dcf(%s): %s", ticker, e)
        return {"intrinsic_value": None, "upside_pct": None, "error": str(e)}


def reverse_dcf(ticker: str, current_price: float, terminal_assumptions: dict) -> dict:
    """
    Solve for the implied revenue growth rate that justifies current_price.
    Uses scipy.optimize.brentq.
    """
    try:
        from scipy.optimize import brentq
        import yfinance as yf

        info = yf.Ticker(ticker).info or {}
        revenue = _safe(info.get("totalRevenue"))
        ebitda_margin = _safe(info.get("ebitdaMargins")) or 0.15
        shares = _safe(info.get("sharesOutstanding")) or 1
        net_debt = (_safe(info.get("totalDebt")) or 0) - (_safe(info.get("totalCash")) or 0)

        if revenue is None or shares is None or shares == 0:
            return {"implied_growth": None, "error": "missing_data"}

        wacc = terminal_assumptions.get("wacc", 0.10)
        terminal_growth = terminal_assumptions.get("terminal_growth", 0.03)
        years = terminal_assumptions.get("years", 5)

        def valuation_error(g):
            rev = revenue
            pv = 0.0
            for i in range(years):
                rev = rev * (1 + g)
                fcf = rev * ebitda_margin * 0.65
                pv += fcf / (1 + wacc) ** (i + 1)
            tv = rev * ebitda_margin * 0.65 * (1 + terminal_growth) / (wacc - terminal_growth)
            pv += tv / (1 + wacc) ** years
            equity = pv - net_debt
            implied_price = equity / shares
            return implied_price - current_price

        implied_g = brentq(valuation_error, -0.30, 1.50, xtol=1e-6)
        return {
            "implied_growth": round(implied_g * 100, 2),
            "interpretation": f"{implied_g*100:.1f}% annual revenue growth implied at current price",
        }
    except Exception as e:
        logger.warning("reverse_dcf(%s): %s", ticker, e)
        return {"implied_growth": None, "error": str(e)}


def compute_comps(ticker: str, peer_tickers: list | None = None) -> dict:
    """Pull yfinance fundamentals for peer set, compare multiples."""
    try:
        import yfinance as yf

        if peer_tickers is None:
            info = yf.Ticker(ticker).info or {}
            sector = info.get("sector", "")
            # Small default peer sets by sector
            peer_map = {
                "Technology": ["MSFT", "AAPL", "GOOGL", "META"],
                "Financial Services": ["JPM", "BAC", "GS", "MS"],
                "Consumer Cyclical": ["AMZN", "HD", "NKE", "MCD"],
                "Healthcare": ["JNJ", "UNH", "ABBV", "MRK"],
                "Energy": ["XOM", "CVX", "COP"],
                "Real Estate": ["PLD", "SPG", "EQR"],
            }
            peer_tickers = peer_map.get(sector, ["SPY"])

        tickers_to_fetch = [ticker] + [p for p in peer_tickers if p != ticker]
        rows = []
        for t in tickers_to_fetch:
            try:
                inf = yf.Ticker(t).info or {}
                rows.append({
                    "ticker": t,
                    "forward_pe": _safe(inf.get("forwardPE")),
                    "ev_ebitda": _safe(inf.get("enterpriseToEbitda")),
                    "price_to_sales": _safe(inf.get("priceToSalesTrailing12Months")),
                    "price_to_book": _safe(inf.get("priceToBook")),
                })
            except Exception:
                continue

        return {"comps_table": rows, "subject_ticker": ticker}
    except Exception as e:
        logger.warning("compute_comps(%s): %s", ticker, e)
        return {"comps_table": [], "error": str(e)}


def sum_of_parts(ticker: str, segments: list[dict]) -> dict:
    """
    Simple sum-of-parts: sum(segment_revenue * multiple) - net_debt / shares_outstanding.
    segments: [{"name": str, "revenue": float, "multiple": float}, ...]
    """
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}
        net_debt = (_safe(info.get("totalDebt")) or 0) - (_safe(info.get("totalCash")) or 0)
        shares = _safe(info.get("sharesOutstanding")) or 1

        segment_values = []
        total_value = 0.0
        for seg in segments:
            rev = float(seg.get("revenue", 0))
            mult = float(seg.get("multiple", 1))
            val = rev * mult
            segment_values.append({
                "name": seg.get("name", "?"),
                "revenue": rev,
                "multiple": mult,
                "value": round(val, 0),
            })
            total_value += val

        equity_value = total_value - net_debt
        per_share = equity_value / shares if shares > 0 else None

        return {
            "total_enterprise_value": round(total_value, 0),
            "net_debt": round(net_debt, 0),
            "equity_value": round(equity_value, 0),
            "intrinsic_per_share": round(per_share, 2) if per_share else None,
            "segments": segment_values,
        }
    except Exception as e:
        logger.warning("sum_of_parts(%s): %s", ticker, e)
        return {"intrinsic_per_share": None, "error": str(e)}
