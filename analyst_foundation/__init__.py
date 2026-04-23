"""
Analyst Foundation — vocabulary layer that computes quant/technical/fundamental features.
Returns data for AI reasoning — no hard trading rules.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def assemble_ai_context(active_tickers: list[str], prices_dict: dict) -> dict:
    """
    Assembles full analytical context for a list of tickers.
    Returns dict keyed by ticker with quant/technical/fundamental features.
    Handles failures gracefully — missing data returns None, doesn't crash.
    """
    import pandas as pd
    from analyst_foundation.quant_features import compute_all_quant_features
    from analyst_foundation.technical_features import compute_all_technical_features
    from analyst_foundation.fundamental.ratios import compute_basic_ratios
    from analyst_foundation.fundamental.quality_scores import (
        piotroski_f_score, altman_z_score, beneish_m_score,
        accruals_ratio, dupont_decomposition,
    )
    from analyst_foundation.fundamental.statement_analysis import analyze_statements
    from analyst_foundation.fundamental.sector_dispatch import compute_sector_specific_metrics
    from analyst_foundation.fundamental.catalysts import compute_catalyst_proximity
    from analyst_foundation.fundamental.valuation import compute_dcf, compute_comps

    context = {}
    for ticker in active_tickers:
        if ticker == "SPAXX":
            context[ticker] = {"note": "money_market_excluded"}
            continue
        try:
            import yfinance as yf
            info = {}
            ohlc = pd.DataFrame()
            returns = pd.Series(dtype=float)
            prices = pd.Series(dtype=float)
            try:
                t = yf.Ticker(ticker)
                hist = t.history(period="2y", auto_adjust=True)
                if not hist.empty:
                    ohlc = hist
                    prices = hist["Close"]
                    returns = prices.pct_change().dropna()
                info = t.info or {}
            except Exception as e:
                logger.warning("assemble_ai_context yfinance(%s): %s", ticker, e)

            result = {}

            # Quant features
            try:
                result["quant"] = compute_all_quant_features(ticker, returns, prices)
            except Exception as e:
                logger.warning("quant_features(%s): %s", ticker, e)
                result["quant"] = None

            # Technical features
            try:
                result["technical"] = compute_all_technical_features(ticker, ohlc)
            except Exception as e:
                logger.warning("technical_features(%s): %s", ticker, e)
                result["technical"] = None

            # Basic ratios
            try:
                result["ratios"] = compute_basic_ratios(ticker)
            except Exception as e:
                logger.warning("ratios(%s): %s", ticker, e)
                result["ratios"] = None

            # Quality scores
            try:
                result["piotroski"] = piotroski_f_score(ticker)
            except Exception as e:
                result["piotroski"] = None

            try:
                result["altman_z"] = altman_z_score(ticker)
            except Exception as e:
                result["altman_z"] = None

            try:
                result["beneish_m"] = beneish_m_score(ticker)
            except Exception as e:
                result["beneish_m"] = None

            try:
                result["accruals"] = accruals_ratio(ticker)
            except Exception as e:
                result["accruals"] = None

            try:
                result["dupont"] = dupont_decomposition(ticker)
            except Exception as e:
                result["dupont"] = None

            # Statement analysis
            try:
                result["statements"] = analyze_statements(ticker)
            except Exception as e:
                result["statements"] = None

            # Sector specific
            try:
                result["sector_metrics"] = compute_sector_specific_metrics(ticker)
            except Exception as e:
                result["sector_metrics"] = None

            # Catalysts
            try:
                result["catalysts"] = compute_catalyst_proximity(ticker)
            except Exception as e:
                result["catalysts"] = None

            context[ticker] = result
        except Exception as e:
            logger.warning("assemble_ai_context(%s) outer error: %s", ticker, e)
            context[ticker] = None

    return context
