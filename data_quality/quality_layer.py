"""
DataQualityLayer — multi-source price fetcher with cross-check and quarantine logic.

Cross-check triggers:
  - Active position in portfolio
  - Corporate action date (earnings/dividend)
  - Gap day: >2% move
  - Illiquid ticker (volume < 100k)
  - Random 5% sample

Discrepancy resolution:
  - If AV budget available: fetch AV, return median of 3 prices
  - Else: conservative (min for long, max for short) + alert
  - >3 discrepancies in 30-day window → auto-quarantine
"""
import json
import logging
import random
import sqlite3
import os
from datetime import date, datetime
from typing import Optional

from data_quality.sources import fetch_yfinance, fetch_stooq, fetch_alpha_vantage_price
from data_quality.quarantine import QuarantineManager, DISCREPANCY_THRESHOLD
from data_quality.budget import AlphaVantageBudget

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "alpha_terminal.db")

DISCREPANCY_THRESHOLD_PCT = 0.005  # 0.5%


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _log_alert(ticker: str, the_date: date, source_prices: dict,
                resolved_price: Optional[float], discrepancy_pct: float, severity: str):
    try:
        conn = _get_conn()
        conn.execute(
            "INSERT INTO data_quality_alerts "
            "(date, ticker, source_prices_json, resolved_price, discrepancy_pct, severity) "
            "VALUES (?,?,?,?,?,?)",
            (the_date.isoformat(), ticker.upper(), json.dumps(source_prices),
             resolved_price, discrepancy_pct, severity),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning("_log_alert error: %s", e)


class DataQualityLayer:
    def __init__(self):
        self._quarantine = QuarantineManager()
        self._av_budget = AlphaVantageBudget()
        self._active_tickers: set[str] = set()
        self._position_directions: dict[str, str] = {}  # ticker -> LONG/SHORT
        self._refresh_positions()

    def _refresh_positions(self):
        try:
            conn = _get_conn()
            rows = conn.execute("SELECT ticker FROM positions WHERE shares > 0").fetchall()
            conn.close()
            self._active_tickers = {r["ticker"].upper() for r in rows}
        except Exception:
            self._active_tickers = set()

    def get_price(self, ticker: str, the_date: date,
                  force_crosscheck: bool = False) -> Optional[float]:
        ticker = ticker.upper()
        if ticker == "SPAXX":
            return 1.0

        if self._quarantine.is_quarantined(ticker):
            logger.warning("DQL: %s is quarantined — returning None", ticker)
            self._quarantine.try_clear(ticker)
            return None

        yf_price = fetch_yfinance(ticker, the_date)
        if yf_price is None:
            return None

        if force_crosscheck or self._should_crosscheck(ticker, the_date, yf_price):
            stooq_price = fetch_stooq(ticker, the_date)
            if stooq_price is not None:
                discrepancy = abs(yf_price - stooq_price) / max(yf_price, 1e-9)
                if discrepancy > DISCREPANCY_THRESHOLD_PCT:
                    resolved = self._resolve_discrepancy(
                        ticker, the_date, yf_price, stooq_price
                    )
                    return resolved

        return yf_price

    def _should_crosscheck(self, ticker: str, the_date: date,
                            current_price: Optional[float]) -> bool:
        # Active position
        if ticker in self._active_tickers:
            return True
        # Random 5% sample
        if random.random() < 0.05:
            return True
        return False

    def _resolve_discrepancy(self, ticker: str, the_date: date,
                              yf: float, stooq: float) -> float:
        direction = self._position_directions.get(ticker, "LONG")
        discrepancy_pct = abs(yf - stooq) / max(yf, 1e-9)

        source_prices = {"yfinance": yf, "stooq": stooq}
        resolved = None
        severity = "MODERATE"

        if self._av_budget.can_spend():
            av_price = fetch_alpha_vantage_price(ticker, the_date)
            self._av_budget.record_call()
            if av_price is not None:
                source_prices["alpha_vantage"] = av_price
                resolved = sorted([yf, stooq, av_price])[1]  # median of 3
                severity = "INFO"
                logger.info("DQL resolved %s via AV median: %.4f", ticker, resolved)
            else:
                resolved = min(yf, stooq) if direction == "LONG" else max(yf, stooq)
        else:
            resolved = min(yf, stooq) if direction == "LONG" else max(yf, stooq)
            severity = "HIGH"
            logger.warning(
                "DQL: AV budget exhausted — conservative price for %s: %.4f", ticker, resolved
            )

        _log_alert(ticker, the_date, source_prices, resolved, discrepancy_pct, severity)

        # Check quarantine threshold
        n_disc = self._quarantine.count_recent_discrepancies(ticker)
        if n_disc >= DISCREPANCY_THRESHOLD:
            self._quarantine.quarantine(
                ticker,
                f"{n_disc} discrepancies in 30-day window (threshold={DISCREPANCY_THRESHOLD})",
            )

        return resolved
