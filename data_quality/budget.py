"""
AlphaVantageBudget — hard 25-req/day limit tracked in SQLite api_spend_log.
Uses category='alpha_vantage_price' to filter AV calls from general API spend.
"""
import os
import sqlite3
import logging
from datetime import date

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "alpha_terminal.db")
DAILY_LIMIT = 25


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_table():
    """Create api_spend_log if it doesn't exist yet (budget_governor also creates it)."""
    try:
        conn = _get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS api_spend_log (
                id INTEGER PRIMARY KEY,
                timestamp TIMESTAMP NOT NULL DEFAULT (datetime('now')),
                model TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                cached_tokens INTEGER DEFAULT 0,
                calculated_cost REAL NOT NULL DEFAULT 0.0
            )
        """)
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning("AlphaVantageBudget: could not ensure table: %s", e)


class AlphaVantageBudget:
    """25 req/day hard limit tracked via api_spend_log table."""

    CATEGORY = "alpha_vantage_price"

    def __init__(self):
        _ensure_table()

    def _count_today(self) -> int:
        try:
            conn = _get_conn()
            today = date.today().isoformat()
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM api_spend_log "
                "WHERE category=? AND date(timestamp)=?",
                (self.CATEGORY, today),
            ).fetchone()
            conn.close()
            return row["n"] if row else 0
        except Exception as e:
            logger.warning("AlphaVantageBudget._count_today error: %s", e)
            return DAILY_LIMIT  # fail safe: assume limit hit

    def can_spend(self) -> bool:
        return self._count_today() < DAILY_LIMIT

    def record_call(self):
        try:
            conn = _get_conn()
            conn.execute(
                "INSERT INTO api_spend_log (timestamp, model, category, "
                "input_tokens, output_tokens, cached_tokens, calculated_cost) "
                "VALUES (datetime('now'), 'alpha_vantage', ?, 0, 0, 0, 0.0)",
                (self.CATEGORY,),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning("AlphaVantageBudget.record_call error: %s", e)

    def remaining_today(self) -> int:
        return max(0, DAILY_LIMIT - self._count_today())
