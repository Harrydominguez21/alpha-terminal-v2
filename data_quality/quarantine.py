"""
QuarantineManager — auto-quarantine tickers with >3 discrepancies in 30-day window.
Clears after 14 days with zero discrepancies.
"""
import os
import sqlite3
import logging
from datetime import datetime, timedelta, date

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "alpha_terminal.db")
DISCREPANCY_THRESHOLD = 3
ROLLING_WINDOW_DAYS = 30
CLEAR_AFTER_DAYS = 14


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


class QuarantineManager:
    def is_quarantined(self, ticker: str) -> bool:
        try:
            conn = _get_conn()
            row = conn.execute(
                "SELECT quarantined_at, cleared_at FROM ticker_quarantine "
                "WHERE ticker=? AND cleared_at IS NULL",
                (ticker.upper(),),
            ).fetchone()
            conn.close()
            return row is not None
        except Exception as e:
            logger.warning("QuarantineManager.is_quarantined error: %s", e)
            return False

    def quarantine(self, ticker: str, reason: str):
        try:
            conn = _get_conn()
            conn.execute(
                """INSERT INTO ticker_quarantine (ticker, quarantined_at, reason)
                   VALUES (?, datetime('now'), ?)
                   ON CONFLICT(ticker) DO UPDATE SET
                       quarantined_at=datetime('now'), reason=excluded.reason,
                       cleared_at=NULL""",
                (ticker.upper(), reason),
            )
            conn.commit()
            conn.close()
            logger.warning("QUARANTINE: %s — %s", ticker, reason)
        except Exception as e:
            logger.warning("QuarantineManager.quarantine error: %s", e)

    def try_clear(self, ticker: str):
        """Clear quarantine if 14 days have passed with zero new discrepancies."""
        try:
            conn = _get_conn()
            row = conn.execute(
                "SELECT quarantined_at FROM ticker_quarantine "
                "WHERE ticker=? AND cleared_at IS NULL",
                (ticker.upper(),),
            ).fetchone()
            if row is None:
                conn.close()
                return
            quarantined_at = datetime.fromisoformat(row["quarantined_at"])
            clear_threshold = quarantined_at + timedelta(days=CLEAR_AFTER_DAYS)
            if datetime.utcnow() < clear_threshold:
                conn.close()
                return
            # Check for any discrepancies since quarantine
            recent = conn.execute(
                "SELECT COUNT(*) AS n FROM data_quality_alerts "
                "WHERE ticker=? AND date >= date(?)",
                (ticker.upper(), quarantined_at.date().isoformat()),
            ).fetchone()
            conn.close()
            if recent and recent["n"] == 0:
                self._clear(ticker)
        except Exception as e:
            logger.warning("QuarantineManager.try_clear error: %s", e)

    def _clear(self, ticker: str):
        try:
            conn = _get_conn()
            conn.execute(
                "UPDATE ticker_quarantine SET cleared_at=datetime('now') WHERE ticker=?",
                (ticker.upper(),),
            )
            conn.commit()
            conn.close()
            logger.info("QUARANTINE CLEARED: %s", ticker)
        except Exception as e:
            logger.warning("QuarantineManager._clear error: %s", e)

    def count_recent_discrepancies(self, ticker: str) -> int:
        try:
            conn = _get_conn()
            cutoff = (date.today() - timedelta(days=ROLLING_WINDOW_DAYS)).isoformat()
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM data_quality_alerts "
                "WHERE ticker=? AND date >= ?",
                (ticker.upper(), cutoff),
            ).fetchone()
            conn.close()
            return row["n"] if row else 0
        except Exception as e:
            logger.warning("QuarantineManager.count_recent_discrepancies error: %s", e)
            return 0
