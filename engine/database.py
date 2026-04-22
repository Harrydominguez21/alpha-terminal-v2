import sqlite3
import os
import pandas as pd
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "alpha_terminal.db")

DEFAULT_POSITIONS = [
    ("AAPL",  50,  178.50, "Core holding - tech bellwether"),
    ("AMZN",  30,  182.00, "Cloud + retail; accumulate PEG < 1.5"),
    ("BRK.B", 40,  370.00, "Value anchor, Buffett allocation"),
    ("MSFT",  35,  415.00, "Base ~$422; strong buy $350-360"),
    ("NVDA",  20,  620.00, "Strong buy fwd P/E < 22, PEG < 0.7"),
    ("O",     80,   52.00, "REIT; accumulate yield > 5.5%"),
    ("SPAXX",  0,    1.00, "Fidelity Govt Money Market — $1 NAV, ~4.9% yield"),
    ("TSLA",  25,  200.00, "High-beta growth; size down in risk-off"),
    ("UNH",   15,  530.00, "Defensive healthcare anchor"),
    ("VTI",  100,  230.00, "Core index; always accumulate 3%+ pullback"),
]


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS positions (
            ticker      TEXT PRIMARY KEY,
            shares      REAL NOT NULL,
            avg_cost    REAL NOT NULL,
            notes       TEXT DEFAULT '',
            updated_at  TEXT DEFAULT (datetime('now'))
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS trade_journal (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            date          TEXT NOT NULL,
            source        TEXT DEFAULT 'manual',
            type          TEXT DEFAULT 'equity',
            ticker        TEXT NOT NULL,
            direction     TEXT NOT NULL,
            entry         REAL,
            target        REAL,
            stop          REAL,
            reasoning     TEXT,
            regime        TEXT,
            confidence    TEXT DEFAULT 'MEDIUM',
            status        TEXT DEFAULT 'open',
            actual_pl     REAL,
            outcome_notes TEXT,
            created_at    TEXT DEFAULT (datetime('now'))
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS hypotheses (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_id             INTEGER,
            hypothesis_text      TEXT NOT NULL,
            original_trade_idea  TEXT,
            original_reasoning   TEXT,
            outcome_summary      TEXT,
            status               TEXT DEFAULT 'pending',
            priority             INTEGER DEFAULT 3,
            test_description     TEXT,
            created_at           TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (trade_id) REFERENCES trade_journal(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS validated_signals (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            hypothesis_id  INTEGER,
            n_samples      INTEGER,
            win_rate       REAL,
            p_value        REAL,
            ci_lower       REAL,
            ci_upper       REAL,
            effect_size    REAL,
            rule_text      TEXT NOT NULL,
            created_at     TEXT DEFAULT (datetime('now')),
            active         INTEGER DEFAULT 1,
            FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(id)
        )
    """)

    # Seed default positions if table is empty
    c.execute("SELECT COUNT(*) FROM positions")
    if c.fetchone()[0] == 0:
        c.executemany(
            "INSERT INTO positions (ticker, shares, avg_cost, notes) VALUES (?,?,?,?)",
            DEFAULT_POSITIONS,
        )
    else:
        # Ensure SPAXX exists in pre-existing databases (migration)
        c.execute("SELECT COUNT(*) FROM positions WHERE ticker='SPAXX'")
        if c.fetchone()[0] == 0:
            c.execute(
                "INSERT INTO positions (ticker, shares, avg_cost, notes) VALUES (?,?,?,?)",
                ("SPAXX", 0, 1.00, "Fidelity Govt Money Market — $1 NAV, ~4.9% yield"),
            )

    conn.commit()
    conn.close()


# ── Positions ──────────────────────────────────────────────────────────────

def get_positions() -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql("SELECT * FROM positions ORDER BY ticker", conn)
    conn.close()
    return df


def upsert_position(ticker: str, shares: float, avg_cost: float, notes: str = ""):
    conn = get_conn()
    conn.execute(
        """INSERT INTO positions (ticker, shares, avg_cost, notes, updated_at)
           VALUES (?,?,?,?,datetime('now'))
           ON CONFLICT(ticker) DO UPDATE SET
               shares=excluded.shares,
               avg_cost=excluded.avg_cost,
               notes=excluded.notes,
               updated_at=excluded.updated_at""",
        (ticker.upper(), shares, avg_cost, notes),
    )
    conn.commit()
    conn.close()


def delete_position(ticker: str):
    conn = get_conn()
    conn.execute("DELETE FROM positions WHERE ticker=?", (ticker.upper(),))
    conn.commit()
    conn.close()


# ── Trade Journal ──────────────────────────────────────────────────────────

def add_trade(
    ticker, direction, entry=None, target=None, stop=None,
    reasoning="", regime="", confidence="MEDIUM",
    source="manual", trade_type="equity", status="open",
):
    conn = get_conn()
    conn.execute(
        """INSERT INTO trade_journal
           (date, source, type, ticker, direction, entry, target, stop,
            reasoning, regime, confidence, status)
           VALUES (date('now'),?,?,?,?,?,?,?,?,?,?,?)""",
        (source, trade_type, ticker.upper(), direction, entry, target, stop,
         reasoning, regime, confidence, status),
    )
    conn.commit()
    conn.close()


def get_trade_journal() -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql(
        "SELECT * FROM trade_journal ORDER BY created_at DESC", conn
    )
    conn.close()
    return df


def update_trade_outcome(trade_id: int, actual_pl: float, outcome_notes: str, status: str = "closed"):
    conn = get_conn()
    conn.execute(
        "UPDATE trade_journal SET actual_pl=?, outcome_notes=?, status=? WHERE id=?",
        (actual_pl, outcome_notes, status, trade_id),
    )
    conn.commit()
    conn.close()


# ── Hypotheses ─────────────────────────────────────────────────────────────

def add_hypothesis(
    hypothesis_text, trade_id=None, original_trade_idea="",
    original_reasoning="", test_description="", priority=3,
    status="pending", outcome_summary="",
):
    conn = get_conn()
    conn.execute(
        """INSERT INTO hypotheses
           (trade_id, hypothesis_text, original_trade_idea, original_reasoning,
            test_description, priority, status, outcome_summary)
           VALUES (?,?,?,?,?,?,?,?)""",
        (trade_id, hypothesis_text, original_trade_idea, original_reasoning,
         test_description, priority, status, outcome_summary),
    )
    conn.commit()
    conn.close()


def get_hypotheses() -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql("SELECT * FROM hypotheses ORDER BY priority, created_at DESC", conn)
    conn.close()
    return df


def update_hypothesis(hyp_id: int, status: str, outcome_summary: str = ""):
    conn = get_conn()
    conn.execute(
        "UPDATE hypotheses SET status=?, outcome_summary=? WHERE id=?",
        (status, outcome_summary, hyp_id),
    )
    conn.commit()
    conn.close()


# ── Validated Signals ──────────────────────────────────────────────────────

def add_validated_signal(
    rule_text, n_samples, win_rate, p_value,
    ci_lower, ci_upper, effect_size, hypothesis_id=None,
):
    conn = get_conn()
    conn.execute(
        """INSERT INTO validated_signals
           (hypothesis_id, n_samples, win_rate, p_value, ci_lower, ci_upper,
            effect_size, rule_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        (hypothesis_id, n_samples, win_rate, p_value, ci_lower, ci_upper,
         effect_size, rule_text),
    )
    conn.commit()
    conn.close()


def get_validated_signals() -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql(
        "SELECT * FROM validated_signals WHERE active=1 ORDER BY win_rate DESC", conn
    )
    conn.close()
    return df


def toggle_signal(signal_id: int, active: int):
    conn = get_conn()
    conn.execute("UPDATE validated_signals SET active=? WHERE id=?", (active, signal_id))
    conn.commit()
    conn.close()
