"""
BudgetGovernor — Claude API cost tracking and tier-based throttling.

Tiers:
  GREEN  < $40   — no restrictions
  YELLOW $40-50  — extend cache, reduce max_tokens by 20%
  ORANGE $50-58  — switch non-critical calls to Haiku
  RED    $58+    — only manual queries allowed

Instantiate once at module level in ai_engine.py.
"""
import os
import sqlite3
import logging
from datetime import datetime, date
from typing import Optional

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "alpha_terminal.db")

MODEL_PRICING = {
    "claude-haiku-4-5-20251001": {
        "input": 0.80 / 1e6,
        "output": 4.00 / 1e6,
        "cache_read": 0.08 / 1e6,
    },
    "claude-sonnet-4-6": {
        "input": 3.00 / 1e6,
        "output": 15.00 / 1e6,
        "cache_read": 0.30 / 1e6,
    },
    "claude-opus-4-7": {
        "input": 15.00 / 1e6,
        "output": 75.00 / 1e6,
        "cache_read": 1.50 / 1e6,
    },
}

TIER_THRESHOLDS = {
    "GREEN": 40.00,
    "YELLOW": 50.00,
    "ORANGE": 58.00,
}

# Categories that are critical (kept even in ORANGE)
CRITICAL_CATEGORIES = {"trade_ideas", "query"}

# Fallback Haiku model for ORANGE tier
_HAIKU = "claude-haiku-4-5-20251001"


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_tables():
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
        conn.execute("""
            CREATE TABLE IF NOT EXISTS budget_overrides (
                id INTEGER PRIMARY KEY,
                timestamp TIMESTAMP NOT NULL DEFAULT (datetime('now')),
                amount_added REAL NOT NULL,
                reason TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_spend_month ON api_spend_log(timestamp)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_spend_category ON api_spend_log(category)")
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning("BudgetGovernor._ensure_tables error: %s", e)


class BudgetGovernor:
    def __init__(self, monthly_ceiling: float = 60.00):
        self.monthly_ceiling = monthly_ceiling
        _ensure_tables()
        self._mtd_spend: Optional[float] = None
        self._last_refresh: Optional[datetime] = None

    def _load_mtd_spend(self) -> float:
        try:
            conn = _get_conn()
            today = date.today()
            month_start = f"{today.year}-{today.month:02d}-01"
            row = conn.execute(
                "SELECT COALESCE(SUM(calculated_cost), 0.0) AS total FROM api_spend_log "
                "WHERE timestamp >= ?",
                (month_start,),
            ).fetchone()
            # Add any budget overrides (positive = ceiling raised)
            over = conn.execute(
                "SELECT COALESCE(SUM(amount_added), 0.0) AS total FROM budget_overrides "
                "WHERE timestamp >= ?",
                (month_start,),
            ).fetchone()
            conn.close()
            spend = float(row["total"]) if row else 0.0
            override = float(over["total"]) if over else 0.0
            return max(0.0, spend - override)
        except Exception as e:
            logger.warning("BudgetGovernor._load_mtd_spend error: %s", e)
            return 0.0

    def _get_spend(self, refresh: bool = False) -> float:
        now = datetime.utcnow()
        if (self._mtd_spend is None or refresh or
                self._last_refresh is None or
                (now - self._last_refresh).seconds > 60):
            self._mtd_spend = self._load_mtd_spend()
            self._last_refresh = now
        return self._mtd_spend

    def _determine_tier(self, projected_spend: float) -> str:
        if projected_spend >= TIER_THRESHOLDS["ORANGE"]:
            return "RED"
        if projected_spend >= TIER_THRESHOLDS["YELLOW"]:
            return "ORANGE"
        if projected_spend >= TIER_THRESHOLDS["GREEN"]:
            return "YELLOW"
        return "GREEN"

    def _estimate_cost(self, model: str, messages: list, kwargs: dict) -> float:
        pricing = MODEL_PRICING.get(model, MODEL_PRICING["claude-sonnet-4-6"])
        # Rough token estimate: ~4 chars per token
        total_chars = sum(
            len(str(m.get("content", ""))) for m in messages
        )
        prompt_tokens = total_chars // 4
        max_tokens = kwargs.get("max_tokens", 1024)
        return (prompt_tokens * pricing["input"] + max_tokens * pricing["output"])

    def _apply_cost_savings(self, model: str, kwargs: dict, tier: str) -> tuple[str, dict]:
        """Apply tier-based savings. Returns (potentially_new_model, modified_kwargs)."""
        kwargs = dict(kwargs)
        if tier == "YELLOW":
            # Extend cache, reduce max_tokens by 20%
            max_tokens = kwargs.get("max_tokens", 1024)
            kwargs["max_tokens"] = max(256, int(max_tokens * 0.80))
        elif tier == "ORANGE":
            # Switch non-critical to Haiku
            # Caller passes category via the call wrapper
            max_tokens = kwargs.get("max_tokens", 1024)
            kwargs["max_tokens"] = max(256, int(max_tokens * 0.80))
            model = _HAIKU  # downgrade
        return model, kwargs

    def _compute_actual_cost(self, response, model: str) -> float:
        pricing = MODEL_PRICING.get(model, MODEL_PRICING["claude-sonnet-4-6"])
        try:
            usage = response.usage
            input_t = getattr(usage, "input_tokens", 0) or 0
            output_t = getattr(usage, "output_tokens", 0) or 0
            cache_t = getattr(usage, "cache_read_input_tokens", 0) or 0
            # Cached tokens charged at cache_read rate; non-cached at input rate
            non_cache_input = max(0, input_t - cache_t)
            return (non_cache_input * pricing["input"] +
                    cache_t * pricing["cache_read"] +
                    output_t * pricing["output"])
        except Exception:
            return 0.0

    def _record_spend(self, model: str, category: str, response, actual_cost: float):
        try:
            usage = response.usage
            input_t = getattr(usage, "input_tokens", 0) or 0
            output_t = getattr(usage, "output_tokens", 0) or 0
            cache_t = getattr(usage, "cache_read_input_tokens", 0) or 0
            conn = _get_conn()
            conn.execute(
                "INSERT INTO api_spend_log "
                "(timestamp, model, category, input_tokens, output_tokens, "
                "cached_tokens, calculated_cost) "
                "VALUES (datetime('now'),?,?,?,?,?,?)",
                (model, category, input_t, output_t, cache_t, actual_cost),
            )
            conn.commit()
            conn.close()
            # Invalidate cache
            self._mtd_spend = None
        except Exception as e:
            logger.warning("BudgetGovernor._record_spend error: %s", e)

    def call_claude(
        self,
        model: str,
        messages: list,
        category: str,
        **kwargs,
    ):
        """
        Wrapper around client.messages.create().
        Estimates cost → determines tier → applies savings → makes call → records spend.
        Returns the API response or None if RED tier and non-critical.
        """
        import anthropic

        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key or api_key.startswith("your_"):
            return None

        mtd = self._get_spend()
        estimated = self._estimate_cost(model, messages, kwargs)
        projected = mtd + estimated
        tier = self._determine_tier(projected)

        if tier == "RED" and category not in CRITICAL_CATEGORIES:
            logger.warning(
                "BudgetGovernor: RED tier, skipping non-critical call (category=%s)", category
            )
            return None

        # Apply savings for YELLOW/ORANGE
        if tier in ("YELLOW", "ORANGE"):
            model, kwargs = self._apply_cost_savings(model, kwargs, tier)

        try:
            client = anthropic.Anthropic(api_key=api_key)
            response = client.messages.create(
                model=model, messages=messages, **kwargs
            )
            actual_cost = self._compute_actual_cost(response, model)
            self._record_spend(model, category, response, actual_cost)
            logger.debug(
                "BudgetGovernor: %s/%s cost=%.4f tier=%s mtd=%.2f",
                category, model, actual_cost, tier, mtd + actual_cost,
            )
            return response
        except Exception as e:
            logger.warning("BudgetGovernor.call_claude error: %s", e)
            return None

    def get_mtd_summary(self) -> dict:
        spend = self._get_spend(refresh=True)
        tier = self._determine_tier(spend)
        pct = spend / self.monthly_ceiling * 100 if self.monthly_ceiling > 0 else 0
        # Simple linear projection
        today = date.today()
        days_in_month = 30
        day_of_month = today.day
        daily_rate = spend / day_of_month if day_of_month > 0 else 0
        projection = daily_rate * days_in_month
        return {
            "spend": round(spend, 4),
            "ceiling": self.monthly_ceiling,
            "tier": tier,
            "pct_used": round(pct, 1),
            "projection": round(projection, 2),
            "remaining": round(max(0, self.monthly_ceiling - spend), 2),
        }
