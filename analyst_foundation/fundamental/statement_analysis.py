"""
Financial statement analysis: trends, margins, cash flow quality, balance sheet health.
"""
import logging
import numpy as np
import pandas as pd
from typing import Optional

logger = logging.getLogger(__name__)


def _safe(val) -> Optional[float]:
    try:
        return float(val) if val is not None else None
    except Exception:
        return None


def _slope(series: pd.Series) -> Optional[float]:
    """Linear slope of a series (normalized)."""
    try:
        s = series.dropna()
        if len(s) < 2:
            return None
        x = np.arange(len(s))
        return float(np.polyfit(x, s.values.astype(float), 1)[0])
    except Exception:
        return None


def _cagr(start: float, end: float, years: int) -> Optional[float]:
    try:
        if start <= 0 or end <= 0 or years <= 0:
            return None
        return float((end / start) ** (1 / years) - 1)
    except Exception:
        return None


def analyze_statements(ticker: str) -> dict:
    result = {
        "revenue_trend": None,
        "margin_trend": None,
        "cash_flow_quality": None,
        "balance_sheet_health": None,
        "common_size": None,
    }
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.info or {}
        fin = t.financials         # annual, columns = dates
        qfin = t.quarterly_financials
        bs = t.balance_sheet
        cf = t.cashflow

        # ── Revenue trend ──────────────────────────────────────────────────
        try:
            if fin is not None and not fin.empty:
                rev_row = None
                for name in ["Total Revenue", "Revenue"]:
                    if name in fin.index:
                        rev_row = fin.loc[name]
                        break
                if rev_row is not None:
                    rev_series = rev_row.dropna().sort_index()
                    rev_vals = rev_series.values.astype(float)
                    qoq = None
                    if qfin is not None and not qfin.empty:
                        for name in ["Total Revenue", "Revenue"]:
                            if name in qfin.index:
                                qrev = qfin.loc[name].dropna().sort_index()
                                if len(qrev) >= 2:
                                    qoq = float(qrev.iloc[-1] / qrev.iloc[-2] - 1) if qrev.iloc[-2] != 0 else None
                                break
                    yoy = float(rev_vals[-1] / rev_vals[-2] - 1) if len(rev_vals) >= 2 and rev_vals[-2] != 0 else None
                    cagr_3yr = _cagr(rev_vals[0], rev_vals[-1], max(len(rev_vals) - 1, 1)) if len(rev_vals) >= 2 else None
                    deceleration = (yoy < _safe(info.get("revenueGrowth", yoy or 0))) if yoy is not None else None
                    result["revenue_trend"] = {
                        "qoq": qoq, "yoy": yoy, "cagr_3yr": cagr_3yr,
                        "deceleration_flag": deceleration,
                        "latest_revenue": float(rev_vals[-1]) if len(rev_vals) else None,
                    }
        except Exception as e:
            logger.warning("revenue_trend(%s): %s", ticker, e)

        # ── Margin trend ───────────────────────────────────────────────────
        try:
            gross_margin = _safe(info.get("grossMargins"))
            op_margin = _safe(info.get("operatingMargins"))
            result["margin_trend"] = {
                "gross_margin_latest": gross_margin,
                "operating_margin_latest": op_margin,
                "gross_margin_slope": None,  # requires multi-period data
                "operating_margin_slope": None,
            }
            if fin is not None and not fin.empty:
                for gname in ["Gross Profit", "Gross Income"]:
                    if gname in fin.index:
                        for rname in ["Total Revenue", "Revenue"]:
                            if rname in fin.index:
                                gp = fin.loc[gname].dropna().sort_index()
                                rv = fin.loc[rname].reindex(gp.index).dropna()
                                if len(gp) >= 2 and len(rv) >= 2:
                                    gm_series = gp / rv
                                    result["margin_trend"]["gross_margin_slope"] = _slope(gm_series)
                                break
                        break
        except Exception as e:
            logger.warning("margin_trend(%s): %s", ticker, e)

        # ── Cash flow quality ──────────────────────────────────────────────
        try:
            net_income = _safe(info.get("netIncomeToCommon"))
            op_cf = None
            capex = None
            if cf is not None and not cf.empty:
                for name in ["Operating Cash Flow", "Total Cash From Operating Activities"]:
                    if name in cf.index:
                        op_cf = _safe(cf.loc[name].iloc[0])
                        break
                for name in ["Capital Expenditure", "Capital Expenditures"]:
                    if name in cf.index:
                        capex = _safe(cf.loc[name].iloc[0])
                        break
            fcf = (op_cf + capex) if (op_cf and capex) else None
            fcf_conversion = (fcf / net_income) if (fcf and net_income and net_income != 0) else None
            capex_intensity = (abs(capex) / _safe(info.get("totalRevenue", 1)) if capex else None)
            result["cash_flow_quality"] = {
                "operating_cash_flow": op_cf,
                "fcf": fcf,
                "fcf_conversion_ratio": fcf_conversion,
                "capex_intensity": capex_intensity,
            }
        except Exception as e:
            logger.warning("cash_flow_quality(%s): %s", ticker, e)

        # ── Balance sheet health ───────────────────────────────────────────
        try:
            current_ratio = _safe(info.get("currentRatio"))
            debt_to_equity = _safe(info.get("debtToEquity"))
            ebitda = _safe(info.get("ebitda"))
            total_debt = _safe(info.get("totalDebt"))
            interest_expense = None
            if fin is not None and not fin.empty:
                for name in ["Interest Expense", "Interest Expense Non Operating"]:
                    if name in fin.index:
                        interest_expense = abs(_safe(fin.loc[name].iloc[0]) or 0)
                        break
            ebit = _safe(info.get("ebit")) or (ebitda * 0.8 if ebitda else None)
            interest_coverage = (ebit / interest_expense) if (ebit and interest_expense and interest_expense > 0) else None
            debt_ebitda = (total_debt / ebitda) if (total_debt and ebitda and ebitda > 0) else None
            result["balance_sheet_health"] = {
                "current_ratio": current_ratio,
                "debt_to_equity": debt_to_equity,
                "debt_to_ebitda": debt_ebitda,
                "interest_coverage": interest_coverage,
            }
        except Exception as e:
            logger.warning("balance_sheet_health(%s): %s", ticker, e)

        # ── Common size ────────────────────────────────────────────────────
        try:
            revenue = _safe(info.get("totalRevenue"))
            if fin is not None and not fin.empty and revenue and revenue > 0:
                def _pct(row_names):
                    for name in row_names:
                        if name in fin.index:
                            val = _safe(fin.loc[name].iloc[0])
                            if val is not None:
                                return abs(val) / revenue
                    return None
                result["common_size"] = {
                    "cogs_pct": _pct(["Cost Of Revenue", "Cost Of Goods Sold"]),
                    "sga_pct": _pct(["Selling General Administrative", "Selling General And Administration"]),
                    "rd_pct": _pct(["Research Development", "Research And Development"]),
                }
        except Exception as e:
            logger.warning("common_size(%s): %s", ticker, e)

    except Exception as e:
        logger.warning("analyze_statements(%s): %s", ticker, e)

    return result
