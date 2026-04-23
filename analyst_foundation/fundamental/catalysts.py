"""
Catalyst proximity: earnings dates, guidance track record, analyst revisions, dividends.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def _safe(val) -> Optional[float]:
    try:
        return float(val) if val is not None else None
    except Exception:
        return None


def compute_catalyst_proximity(ticker: str) -> dict:
    result = {
        "next_earnings_date": None,
        "guidance_track_record": None,
        "analyst_revisions": None,
        "ex_dividend_date": None,
    }
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.info or {}

        # Next earnings date
        try:
            cal = t.calendar
            if cal is not None:
                if hasattr(cal, "T"):
                    cal = cal.T
                if isinstance(cal, dict) and "Earnings Date" in cal:
                    result["next_earnings_date"] = str(cal["Earnings Date"][0])
                elif hasattr(cal, "columns") and "Earnings Date" in cal.columns:
                    result["next_earnings_date"] = str(cal["Earnings Date"].iloc[0])
        except Exception:
            pass

        # Guidance track record from earnings history
        try:
            hist = t.earnings_history
            if hist is not None and not hist.empty and "epsEstimate" in hist.columns and "epsActual" in hist.columns:
                beats = (hist["epsActual"] > hist["epsEstimate"]).sum()
                total = hist["epsEstimate"].notna().sum()
                result["guidance_track_record"] = {
                    "eps_beats": int(beats),
                    "total_reported": int(total),
                    "beat_rate": round(beats / total, 3) if total > 0 else None,
                }
        except Exception:
            pass

        # Analyst revisions
        try:
            result["analyst_revisions"] = {
                "recommendation_mean": _safe(info.get("recommendationMean")),
                "number_of_analysts": _safe(info.get("numberOfAnalystOpinions")),
                "target_mean_price": _safe(info.get("targetMeanPrice")),
                "target_high_price": _safe(info.get("targetHighPrice")),
                "target_low_price": _safe(info.get("targetLowPrice")),
            }
        except Exception:
            pass

        # Ex-dividend date
        try:
            ex_div = info.get("exDividendDate")
            if ex_div:
                import datetime
                if isinstance(ex_div, (int, float)):
                    result["ex_dividend_date"] = str(datetime.date.fromtimestamp(ex_div))
                else:
                    result["ex_dividend_date"] = str(ex_div)
        except Exception:
            pass

    except Exception as e:
        logger.warning("compute_catalyst_proximity(%s): %s", ticker, e)

    return result
