import sqlite3
import os
import pandas as pd
from datetime import datetime


def _add_col(cursor, table: str, col: str, col_def: str):
    """Add column to table if it doesn't already exist (SQLite lacks IF NOT EXISTS for columns)."""
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
    except sqlite3.OperationalError:
        pass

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

    # ── Packet 02 migrations ──────────────────────────────────────────────
    _add_col(c, "trade_journal", "reasoning_trace_json", "TEXT")
    _add_col(c, "trade_journal", "prior_probability",    "REAL")
    _add_col(c, "trade_journal", "posterior_probability","REAL")
    _add_col(c, "trade_journal", "brier_score",          "REAL")
    _add_col(c, "trade_journal", "brier_computed_at",    "TEXT")

    c.execute("""
        CREATE TABLE IF NOT EXISTS kill_criteria_log (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_id       INTEGER NOT NULL,
            criterion_text TEXT NOT NULL,
            fired_at       TEXT,
            fired_value    TEXT,
            FOREIGN KEY (trade_id) REFERENCES trade_journal(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS idea_rejections (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp           TEXT DEFAULT (datetime('now')),
            rejection_reasons   TEXT,
            partial_trace_json  TEXT,
            regenerated         INTEGER DEFAULT 0
        )
    """)

    # ── Packet 03 migrations — Data Quality Layer ─────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS data_quality_alerts (
            id                   INTEGER PRIMARY KEY,
            date                 DATE NOT NULL,
            ticker               TEXT NOT NULL,
            source_prices_json   TEXT NOT NULL,
            resolved_price       REAL,
            discrepancy_pct      REAL,
            severity             TEXT
        )
    """)
    c.execute(
        "CREATE INDEX IF NOT EXISTS idx_dqa_ticker_date ON data_quality_alerts(ticker, date)"
    )
    c.execute("""
        CREATE TABLE IF NOT EXISTS ticker_quarantine (
            ticker          TEXT PRIMARY KEY,
            quarantined_at  TIMESTAMP NOT NULL,
            reason          TEXT,
            cleared_at      TIMESTAMP
        )
    """)

    # ── Packet 03 migrations — Budget Governor ────────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS api_spend_log (
            id              INTEGER PRIMARY KEY,
            timestamp       TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            model           TEXT NOT NULL DEFAULT '',
            category        TEXT NOT NULL DEFAULT '',
            input_tokens    INTEGER NOT NULL DEFAULT 0,
            output_tokens   INTEGER NOT NULL DEFAULT 0,
            cached_tokens   INTEGER DEFAULT 0,
            calculated_cost REAL NOT NULL DEFAULT 0.0
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_spend_month ON api_spend_log(timestamp)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_spend_category ON api_spend_log(category)")
    c.execute("""
        CREATE TABLE IF NOT EXISTS budget_overrides (
            id           INTEGER PRIMARY KEY,
            timestamp    TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            amount_added REAL NOT NULL,
            reason       TEXT
        )
    """)

    # ── Packet 04 stubs — Bayesian Calibration ────────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS posteriors (
            setup_type          TEXT NOT NULL,
            regime              TEXT NOT NULL,
            confidence_level    TEXT NOT NULL,
            alpha               REAL NOT NULL DEFAULT 2.0,
            beta                REAL NOT NULL DEFAULT 2.0,
            n                   INTEGER NOT NULL DEFAULT 0,
            updated_at          TIMESTAMP,
            PRIMARY KEY (setup_type, regime, confidence_level)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS calibrator_versions (
            version               INTEGER PRIMARY KEY,
            method                TEXT NOT NULL,
            model_blob            BLOB NOT NULL,
            trained_at            TIMESTAMP NOT NULL,
            n_samples             INTEGER NOT NULL,
            brier_on_training_set REAL,
            active                BOOLEAN DEFAULT FALSE
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS drift_state (
            date                     DATE PRIMARY KEY,
            rolling_wr               REAL,
            rolling_excess           REAL,
            rolling_brier            REAL,
            all_time_wr_lower_ci     REAL,
            all_time_excess_lower_ci REAL,
            all_time_brier_upper_ci  REAL,
            mode                     TEXT NOT NULL,
            mode_reason              TEXT
        )
    """)

    # ── Packet 05 stubs — Paper Trading Engine ────────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS paper_trades (
            id                     INTEGER PRIMARY KEY,
            created_at             TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            ticker                 TEXT NOT NULL,
            direction              TEXT NOT NULL,
            tier                   TEXT NOT NULL DEFAULT 'TIER_0',
            arm_id                 TEXT NOT NULL,
            entry_price            REAL NOT NULL,
            target                 REAL NOT NULL,
            stop                   REAL NOT NULL,
            position_size_pct      REAL NOT NULL,
            reasoning_trace_json   TEXT NOT NULL,
            kill_criteria_json     TEXT NOT NULL,
            catalyst_path_json     TEXT,
            prior_probability      REAL NOT NULL,
            posterior_probability  REAL NOT NULL,
            status                 TEXT NOT NULL DEFAULT 'OPEN',
            closed_at              TIMESTAMP,
            close_reason           TEXT,
            close_price            REAL,
            realized_pl            REAL,
            brier_score            REAL,
            running_mfe            REAL,
            running_mae            REAL,
            first_evaluable_date   DATE,
            last_evaluated_through DATE,
            baseline_return        REAL,
            excess_return          REAL,
            beat_baseline          BOOLEAN
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS tier_state (
            arm_id                TEXT PRIMARY KEY,
            current_tier          TEXT NOT NULL,
            promoted_at           TIMESTAMP,
            n_observations        INTEGER DEFAULT 0,
            rolling_excess_return REAL,
            lower_ci              REAL,
            upper_ci              REAL,
            posterior_mean        REAL,
            last_evaluated        TIMESTAMP
        )
    """)

    # ── Packet 06 stubs — Context Assembly ───────────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS context_assembly_log (
            id                 INTEGER PRIMARY KEY,
            timestamp          TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            idea_id            INTEGER,
            included_trade_ids TEXT,
            inclusion_reasons  TEXT,
            total_candidates   INTEGER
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
    reasoning_trace_json=None, prior_probability=None, posterior_probability=None,
):
    """Insert a trade and return the new trade ID."""
    conn = get_conn()
    cursor = conn.execute(
        """INSERT INTO trade_journal
           (date, source, type, ticker, direction, entry, target, stop,
            reasoning, regime, confidence, status,
            reasoning_trace_json, prior_probability, posterior_probability)
           VALUES (date('now'),?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (source, trade_type, ticker.upper(), direction, entry, target, stop,
         reasoning, regime, confidence, status,
         reasoning_trace_json, prior_probability, posterior_probability),
    )
    trade_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return trade_id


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


def update_brier_score(trade_id: int, brier_score: float):
    conn = get_conn()
    conn.execute(
        "UPDATE trade_journal SET brier_score=?, brier_computed_at=datetime('now') WHERE id=?",
        (brier_score, trade_id),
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


# ── Kill Criteria Log ──────────────────────────────────────────────────────

def add_kill_criterion(trade_id: int, criterion_text: str):
    conn = get_conn()
    conn.execute(
        "INSERT INTO kill_criteria_log (trade_id, criterion_text) VALUES (?,?)",
        (trade_id, criterion_text),
    )
    conn.commit()
    conn.close()


def get_kill_criteria(trade_id: int = None) -> pd.DataFrame:
    conn = get_conn()
    if trade_id is not None:
        df = pd.read_sql(
            "SELECT * FROM kill_criteria_log WHERE trade_id=? ORDER BY id",
            conn, params=(trade_id,),
        )
    else:
        df = pd.read_sql("SELECT * FROM kill_criteria_log ORDER BY trade_id, id", conn)
    conn.close()
    return df


def fire_kill_criterion(log_id: int, fired_value: str):
    conn = get_conn()
    conn.execute(
        "UPDATE kill_criteria_log SET fired_at=datetime('now'), fired_value=? WHERE id=?",
        (fired_value, log_id),
    )
    conn.commit()
    conn.close()


# ── Idea Rejections ────────────────────────────────────────────────────────

def log_idea_rejection(rejection_reasons: str, partial_trace_json: str = "", regenerated: bool = False):
    conn = get_conn()
    conn.execute(
        "INSERT INTO idea_rejections (rejection_reasons, partial_trace_json, regenerated) VALUES (?,?,?)",
        (rejection_reasons, partial_trace_json, int(regenerated)),
    )
    conn.commit()
    conn.close()


def get_idea_rejections() -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql("SELECT * FROM idea_rejections ORDER BY timestamp DESC", conn)
    conn.close()
    return df
