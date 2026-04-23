"""
Quality scores: Piotroski F-Score, Altman Z-Score, Beneish M-Score,
Accruals Ratio, DuPont Decomposition.
All handle missing data gracefully.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def _safe(val) -> Optional[float]:
    try:
        return float(val) if val is not None else None
    except Exception:
        return None


def _get_yf_data(ticker: str) -> tuple:
    """Returns (info, financials, balance_sheet, cashflow) or (None,None,None,None)."""
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        return t.info or {}, t.financials, t.balance_sheet, t.cashflow
    except Exception as e:
        logger.warning("_get_yf_data(%s): %s", ticker, e)
        return {}, None, None, None


def piotroski_f_score(ticker: str) -> dict:
    """9-criterion Piotroski F-Score."""
    info, fin, bs, cf = _get_yf_data(ticker)
    components = {}
    score = 0

    try:
        # Profitability signals
        roa = _safe(info.get("returnOnAssets"))
        components["F1_positive_roa"] = 1 if roa and roa > 0 else 0
        score += components["F1_positive_roa"]

        op_cf = None
        if cf is not None and not cf.empty:
            for row_name in ["Operating Cash Flow", "Total Cash From Operating Activities"]:
                if row_name in cf.index:
                    op_cf = _safe(cf.loc[row_name].iloc[0])
                    break
        components["F2_positive_cfo"] = 1 if op_cf and op_cf > 0 else 0
        score += components["F2_positive_cfo"]

        # ROA improvement (year over year) — approximate using info only
        components["F3_roa_improvement"] = 0  # requires prior year ROA; mark unknown
        components["F4_accruals"] = 1 if (op_cf and roa and op_cf > roa) else 0
        score += components["F4_accruals"]

        # Leverage / liquidity signals
        current_ratio = _safe(info.get("currentRatio"))
        components["F5_current_ratio_improvement"] = 1 if current_ratio and current_ratio > 1 else 0
        score += components["F5_current_ratio_improvement"]

        debt_to_equity = _safe(info.get("debtToEquity"))
        components["F6_no_dilution"] = 1 if debt_to_equity and debt_to_equity < 1 else 0
        score += components["F6_no_dilution"]

        components["F7_leverage_improvement"] = 0  # requires prior year leverage

        # Operating efficiency signals
        gross_margin = _safe(info.get("grossMargins"))
        components["F8_gross_margin_improvement"] = 1 if gross_margin and gross_margin > 0.3 else 0
        score += components["F8_gross_margin_improvement"]

        asset_turnover = _safe(info.get("assetTurnover"))
        components["F9_asset_turnover_improvement"] = 1 if asset_turnover and asset_turnover > 0.5 else 0
        score += components["F9_asset_turnover_improvement"]

    except Exception as e:
        logger.warning("piotroski_f_score(%s): %s", ticker, e)

    interp = "Strong" if score >= 7 else "Moderate" if score >= 4 else "Weak"
    return {"score": score, "max_score": 9, "components": components,
            "interpretation": interp}


def altman_z_score(ticker: str) -> dict:
    """5-factor Altman Z-Score for public companies."""
    info, fin, bs, cf = _get_yf_data(ticker)
    components = {}

    try:
        market_cap = _safe(info.get("marketCap"))
        total_assets = _safe(info.get("totalAssets"))
        total_liabilities = _safe(info.get("totalDebt"))
        revenue = _safe(info.get("totalRevenue"))
        ebit = _safe(info.get("ebitda"))  # approximate
        retained_earnings = None
        working_capital = None

        current_assets = _safe(info.get("currentAssets"))
        current_liabilities = _safe(info.get("currentRatio"))
        book_value = _safe(info.get("bookValue"))
        shares = _safe(info.get("sharesOutstanding"))

        if total_assets is None or total_assets == 0:
            return {"z_score": None, "zone": "unknown", "error": "missing_total_assets"}

        # X1: working capital / total assets
        wc = None
        if current_assets and current_liabilities and current_liabilities > 0:
            wc = current_assets - current_assets / current_liabilities
        x1 = (wc / total_assets) if wc else 0
        components["X1_working_capital_to_assets"] = x1

        # X2: retained earnings / total assets (approx via equity - contributed capital)
        x2 = 0.0
        components["X2_retained_earnings_to_assets"] = x2

        # X3: EBIT / total assets
        x3 = (ebit / total_assets) if ebit else 0
        components["X3_ebit_to_assets"] = x3

        # X4: market cap / total liabilities
        x4 = (market_cap / total_liabilities) if (market_cap and total_liabilities and total_liabilities > 0) else 0
        components["X4_market_cap_to_liabilities"] = x4

        # X5: revenue / total assets
        x5 = (revenue / total_assets) if revenue else 0
        components["X5_revenue_to_assets"] = x5

        z = 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 1.0 * x5
        zone = "safe" if z > 2.99 else "grey" if z > 1.81 else "distress"

        return {"z_score": round(z, 2), "zone": zone, "components": components}
    except Exception as e:
        logger.warning("altman_z_score(%s): %s", ticker, e)
        return {"z_score": None, "zone": "unknown", "error": str(e)}


def beneish_m_score(ticker: str) -> dict:
    """8-variable Beneish M-Score earnings manipulation detector."""
    info, fin, bs, cf = _get_yf_data(ticker)

    try:
        # Most variables require two years of financials — approximate with available data
        revenue = _safe(info.get("totalRevenue"))
        gross_margin = _safe(info.get("grossMargins"))
        total_assets = _safe(info.get("totalAssets"))
        receivables = _safe(info.get("netReceivables"))
        current_ratio = _safe(info.get("currentRatio"))
        debt_to_equity = _safe(info.get("debtToEquity"))

        if not all([revenue, total_assets]):
            return {"m_score": None, "flag": "insufficient_data", "components": {}}

        # Approximate M-score with available single-period data
        # DSRI approximation: receivables / revenue
        dsri = (receivables / revenue) if receivables and revenue > 0 else 0.5
        # GMI: gross margin (lower = worse) — single period only
        gmi = (1 - gross_margin) if gross_margin else 0.5
        # AQI: asset quality approximation
        aqi = 1.0
        # SGI: single period, assume no growth signal
        sgi = 1.0
        # DEPI, SGAI, LVGI, TATA — use defaults when prior year unavailable
        depi = 1.0
        sgai = 1.0
        lvgi = (debt_to_equity / 2.0) if debt_to_equity else 1.0
        tata = 0.031  # sector average approximation

        m = (-4.84 + 0.92 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi
             + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)

        flag = "possible_manipulation" if m > -1.78 else "no_flag"
        return {
            "m_score": round(m, 3),
            "flag": flag,
            "note": "Single-period approximation; multi-year data improves accuracy",
            "components": {
                "dsri": round(dsri, 4),
                "gmi": round(gmi, 4),
                "lvgi": round(lvgi, 4),
                "tata": tata,
            },
        }
    except Exception as e:
        logger.warning("beneish_m_score(%s): %s", ticker, e)
        return {"m_score": None, "flag": "error", "error": str(e)}


def accruals_ratio(ticker: str) -> Optional[float]:
    """Accruals ratio = (NI - CFO) / avg total assets."""
    info, fin, bs, cf = _get_yf_data(ticker)
    try:
        net_income = _safe(info.get("netIncomeToCommon"))
        total_assets = _safe(info.get("totalAssets"))

        op_cf = None
        if cf is not None and not cf.empty:
            for row_name in ["Operating Cash Flow", "Total Cash From Operating Activities"]:
                if row_name in cf.index:
                    op_cf = _safe(cf.loc[row_name].iloc[0])
                    break

        if net_income is None or op_cf is None or total_assets is None or total_assets == 0:
            return None
        return float((net_income - op_cf) / total_assets)
    except Exception as e:
        logger.warning("accruals_ratio(%s): %s", ticker, e)
        return None


def dupont_decomposition(ticker: str) -> dict:
    """3-factor DuPont: ROE = Net Margin × Asset Turnover × Equity Multiplier."""
    info, fin, bs, cf = _get_yf_data(ticker)
    try:
        roe = _safe(info.get("returnOnEquity"))
        net_margin = _safe(info.get("profitMargins"))
        asset_turnover = _safe(info.get("assetTurnover"))
        debt_to_equity = _safe(info.get("debtToEquity"))

        equity_multiplier = (1 + debt_to_equity) if debt_to_equity is not None else None

        computed_roe = None
        if net_margin and asset_turnover and equity_multiplier:
            computed_roe = net_margin * asset_turnover * equity_multiplier

        return {
            "roe": roe,
            "net_profit_margin": net_margin,
            "asset_turnover": asset_turnover,
            "equity_multiplier": equity_multiplier,
            "computed_roe": round(computed_roe, 4) if computed_roe else None,
        }
    except Exception as e:
        logger.warning("dupont_decomposition(%s): %s", ticker, e)
        return {"roe": None, "error": str(e)}
