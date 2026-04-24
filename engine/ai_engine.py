"""
AI engine — Claude API integration with web_search tool.
Gracefully degrades to placeholder text when API key is missing.

Model tiers:
  MODEL_FAST     — Haiku:  data formatting, sector summaries, watchlist one-liners
  MODEL_ANALYSIS — Sonnet: news impact, macro interpretation, F&G narrative, NL queries
  MODEL_DEEP     — Opus:   trade ideas with full reasoning, post-mortem, self-calibration
"""
import os
import json
import time
import random
import pandas as pd

# ── Model tier constants ───────────────────────────────────────────────────
MODEL_FAST     = "claude-haiku-4-5-20251001"
MODEL_ANALYSIS = "claude-sonnet-4-6"
MODEL_DEEP     = "claude-opus-4-7"

# ── Budget Governor singleton ──────────────────────────────────────────────
try:
    from engine.budget_governor import BudgetGovernor as _BudgetGovernor
    budget_governor = _BudgetGovernor(monthly_ceiling=60.00)
except Exception:
    budget_governor = None

_ai_cache: dict = {}
_ai_cache_ttl: dict = {}
AI_CACHE_SECONDS = 600  # 10 min for AI responses


def _is_fresh(key: str) -> bool:
    return key in _ai_cache and (time.time() - _ai_cache_ttl.get(key, 0)) < AI_CACHE_SECONDS


def _set(key: str, value):
    _ai_cache[key] = value
    _ai_cache_ttl[key] = time.time()


def _build_ai_context() -> str:
    """Build portfolio context block injected into every major AI call.

    Pulls from DB: validated signals, last 20 trades, calibration summary,
    active calibration correction notes.
    """
    try:
        from engine import database as db
        parts = []

        # 1. Validated signals (active=1)
        try:
            sig_df = db.get_validated_signals()
            if not sig_df.empty:
                parts.append("=== VALIDATED SIGNALS (treat as confirmed trading rules) ===")
                for _, row in sig_df.iterrows():
                    parts.append(
                        f"• {row['rule_text']} | "
                        f"WinRate={float(row.get('win_rate', 0))*100:.1f}% | "
                        f"p={float(row.get('p_value', 0)):.4f} | "
                        f"N={row.get('n_samples', '?')}"
                    )
        except Exception:
            pass

        # 2. Last 20 trade journal entries
        try:
            journal_df = db.get_trade_journal()
            if not journal_df.empty:
                recent = journal_df.head(20)
                parts.append("\n=== RECENT TRADE JOURNAL (last 20 entries) ===")
                for _, row in recent.iterrows():
                    pl = row.get("actual_pl")
                    pl_str = f"P&L=${float(pl):+,.0f}" if (pl is not None and pd.notna(pl)) else "P&L=open"
                    summary = str(row.get("reasoning", ""))[:80]
                    parts.append(
                        f"#{row['id']} {row.get('ticker','?')} {row.get('direction','?')} | "
                        f"Conf={row.get('confidence','?')} | Regime={row.get('regime','?')} | "
                        f"Status={row.get('status','?')} | {pl_str} | {summary}"
                    )
        except Exception:
            pass

        # 3. Calibration summary (win rate by confidence, directional bias)
        try:
            journal_df = db.get_trade_journal()
            closed = (journal_df[journal_df["status"] == "closed"]
                      if not journal_df.empty else pd.DataFrame())
            if not closed.empty and "confidence" in closed.columns and "actual_pl" in closed.columns:
                parts.append("\n=== CALIBRATION SUMMARY ===")
                for conf in ["HIGH", "MEDIUM", "UNVALIDATED"]:
                    subset = closed[closed["confidence"].str.upper().str.contains(conf, na=False)]
                    if not subset.empty:
                        wins = (subset["actual_pl"].fillna(0) > 0).sum()
                        total = len(subset)
                        wr = wins / total * 100 if total else 0
                        parts.append(f"• {conf}: {wr:.1f}% win rate ({wins}/{total} trades)")
                if "direction" in closed.columns:
                    for direction in ["LONG", "SHORT"]:
                        subset = closed[closed["direction"] == direction]
                        if not subset.empty:
                            wins = (subset["actual_pl"].fillna(0) > 0).sum()
                            parts.append(
                                f"• {direction} directional bias: "
                                f"{wins/len(subset)*100:.1f}% win rate ({len(subset)} trades)"
                            )
        except Exception:
            pass

        # 4. Active calibration corrections (from [CALIBRATION] hypotheses)
        try:
            hyp_df = db.get_hypotheses()
            if not hyp_df.empty:
                calib = hyp_df[hyp_df["hypothesis_text"].str.startswith("[CALIBRATION]", na=False)]
                if not calib.empty:
                    parts.append("\n=== ACTIVE CALIBRATION CORRECTIONS ===")
                    for _, row in calib.head(5).iterrows():
                        note = row["hypothesis_text"].replace("[CALIBRATION] ", "")
                        parts.append(f"• {note}")
        except Exception:
            pass

        # 5. Meta-reasoning vocabulary
        parts.append("""
=== META-REASONING VOCABULARY ===

Known biases to self-check against when generating reasoning:
- Recency bias: Overweighting recent outcomes vs base rates
- Narrative fallacy: Preferring stories over data
- Confirmation bias: Seeking evidence supporting prior conclusion
- Base rate neglect: Ignoring historical frequency
- Survivorship bias: Only seeing survivors in the dataset
- Regime blindness: Assuming current regime is permanent

Epistemic rules to apply:
- Correlation is not causation
- A model validated in regime A is not validated in regime B
- P-values don't measure effect size; check both
- A hypothesis you can't state how to falsify is not a hypothesis

When you invoke a feature in your reasoning, cite it by name.
When you identify a bias risk in your own reasoning, flag it explicitly.""")

        return "\n".join(parts)
    except Exception:
        return ""


def get_client():
    """Return Anthropic client if key is available, else None."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        return None
    try:
        import anthropic
        return anthropic.Anthropic(api_key=api_key)
    except Exception:
        return None


def _call_claude(
    prompt: str,
    system: str = "",
    use_search: bool = False,
    model: str = MODEL_ANALYSIS,
    max_tokens: int = 1024,
    category: str = "query",
) -> str:
    """Core Claude call routed through BudgetGovernor when available."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        return ""

    def _invoke(kw: dict):
        if budget_governor is not None:
            return budget_governor.call_claude(
                model=model, messages=messages, category=category, **kw
            )
        import anthropic
        c = anthropic.Anthropic(api_key=api_key)
        return c.messages.create(model=model, messages=messages, **kw)

    try:
        messages = [{"role": "user", "content": prompt}]
        kwargs: dict = {"max_tokens": max_tokens}
        if system:
            kwargs["system"] = system
        if use_search:
            kwargs["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]

        resp = None
        try:
            resp = _invoke(kwargs)
        except Exception:
            pass  # Fall through to web_search-free retry below

        # BudgetGovernor swallows tool errors and returns None — retry without tools
        if resp is None and use_search:
            fallback = {k: v for k, v in kwargs.items() if k != "tools"}
            resp = _invoke(fallback)

        if resp is None:
            return "[Budget ceiling reached — call skipped]"

        text_parts = [block.text for block in resp.content if hasattr(block, "text")]
        return "\n".join(text_parts).strip()
    except Exception as e:
        return f"[AI unavailable: {e}]"


# ── Regime detection ───────────────────────────────────────────────────────

def detect_regime(vix: float, spread: float, fg_score: float) -> dict:
    """Classify market regime."""
    if vix > 30 or fg_score < 25:
        regime = "CRISIS"
        color = "#ff4757"
        description = "High volatility / risk-off — reduce exposure, tighten stops"
    elif vix > 20 or fg_score < 45:
        regime = "CAUTION"
        color = "#ffa502"
        description = "Elevated uncertainty — size down, prefer defensives"
    elif vix < 15 and fg_score > 70:
        regime = "RISK-ON"
        color = "#00d4aa"
        description = "Low vol, greed territory — watch for complacency"
    else:
        regime = "NEUTRAL"
        color = "#e8e8e8"
        description = "Mixed signals — balanced positioning"
    return {"regime": regime, "color": color, "description": description}


# ── Portfolio AI signals ───────────────────────────────────────────────────

VALUATION_ANCHORS = {
    "MSFT":  "Base ~$422; strong buy $350-360 🟡",
    "NVDA":  "Strong buy fwd P/E < 22, PEG < 0.7 🟡",
    "AMZN":  "Accumulate PEG < 1.5 🟡",
    "O":     "Accumulate yield > 5.5% 🟡",
    "VTI":   "Always accumulate 3%+ pullback in risk-on 🟢",
    "AAPL":  "Accumulate below 25x fwd earnings 🟡",
    "TSLA":  "High-beta; size down in risk-off 🔴",
    "BRK-B": "Value anchor; hold through cycles 🟡",
    "UNH":   "Defensive; accumulate on healthcare selloffs 🟡",
    "SPAXX": "Capital preservation — $1 NAV 🟢",
}


def get_portfolio_signals(portfolio_df, regime: str) -> dict:
    """Return dict of {ticker: signal_str} for display."""
    signals = {}
    for _, row in portfolio_df.iterrows():
        ticker = row["ticker"]

        # Cash / money-market: fixed signal regardless of regime
        if ticker == "SPAXX":
            signals[ticker] = "Cash — ~4.9% yield 🟢 HIGH"
            continue

        pnl_pct = row.get("pnl_pct", 0)

        # Simple rule-based signals
        if pnl_pct > 20:
            sig = "HOLD — trim if > 20% portfolio 🟡"
        elif pnl_pct < -15:
            sig = "REVIEW — assess thesis 🔴"
        elif regime == "CRISIS":
            sig = "RISK-OFF — reduce 🔴"
        else:
            anchor = VALUATION_ANCHORS.get(ticker.replace(".", "-"), "")
            sig = anchor if anchor else "HOLD 🟡"
        signals[ticker] = sig
    return signals


# ── Alert banner ──────────────────────────────────────────────────────────

def get_top_alert(vix: float, fg_score: float, spread: float) -> dict:
    regime_info = detect_regime(vix, spread, fg_score)
    regime = regime_info["regime"]

    messages = {
        "CRISIS": f"⚠️  CRISIS REGIME DETECTED — VIX {vix:.1f}, F&G {fg_score:.0f}/100 — Reduce equity exposure, buy tail hedges | 🔴 UNVALIDATED threshold",
        "CAUTION": f"⚡ CAUTION — Elevated vol VIX {vix:.1f}, F&G {fg_score:.0f}/100 — Size down new positions | 🟡 MEDIUM confidence",
        "RISK-ON": f"✅ RISK-ON — Low vol VIX {vix:.1f}, F&G {fg_score:.0f}/100 — Momentum environment, watch for reversal | 🟢 HIGH confidence",
        "NEUTRAL": f"📊 NEUTRAL REGIME — VIX {vix:.1f}, F&G {fg_score:.0f}/100 — Balanced positioning; monitor macro catalysts | 🟡 MEDIUM confidence",
    }
    return {
        "text": messages.get(regime, messages["NEUTRAL"]),
        "color": regime_info["color"],
        "regime": regime,
    }


# ── Macro interpretation ──────────────────────────────────────────────────

def analyze_macro(macro_data: dict) -> str:
    cache_key = f"macro_analysis_{macro_data.get('VIX', 0):.0f}"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    vix = macro_data.get("VIX", 18)
    spread = macro_data.get("spread_10_2", 0)
    y10 = macro_data.get("yield_10y", 4.5)
    y2 = macro_data.get("yield_2y", 4.8)
    dxy = macro_data.get("DXY", 104)
    hyg = macro_data.get("HYG", 76)

    ai_ctx = _build_ai_context()
    ctx_block = f"\n\nPortfolio context:\n{ai_ctx}" if ai_ctx else ""

    prompt = f"""Analyze current macro conditions for a long-only US equity portfolio.
Data: VIX={vix:.1f}, 10Y={y10:.2f}%, 2Y={y2:.2f}%, 10-2 spread={spread:.2f}%, DXY={dxy:.1f}, HYG=${hyg:.2f}{ctx_block}
Provide a 3-sentence interpretation covering: (1) vol regime, (2) yield curve signal, (3) credit/dollar implication.
End each sentence with a confidence tag: 🟢 HIGH, 🟡 MEDIUM, or 🔴 UNVALIDATED."""

    result = _call_claude(prompt, model=MODEL_ANALYSIS, use_search=False, category="macro_analysis")
    if not result:
        # Placeholder
        curve_signal = "inverted" if spread < 0 else "normalizing"
        result = (
            f"VIX at {vix:.1f} indicates {'elevated' if vix > 20 else 'contained'} volatility — "
            f"{'risk-off positioning warranted' if vix > 20 else 'constructive equity backdrop'}. 🟢 HIGH\n"
            f"Yield curve is {curve_signal} (10-2 spread {spread:+.2f}%) — "
            f"{'recession watch elevated' if spread < -0.2 else 'growth expectations moderating'}. 🟡 MEDIUM\n"
            f"DXY at {dxy:.1f} and HYG at ${hyg:.2f} suggest "
            f"{'dollar strength pressuring EM/commodities' if dxy > 105 else 'neutral dollar regime'}. 🟡 MEDIUM"
        )

    _set(cache_key, result)
    return result


# ── Fear & Greed interpretation ────────────────────────────────────────────

def analyze_fear_greed(fg_data: dict) -> str:
    # Sonnet: narrative interpretation of composite sentiment gauge
    score = fg_data.get("composite", 50)
    cache_key = f"fg_analysis_{score:.0f}"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    # Derive label for fallback and prompt context
    if score >= 75:
        label, implication = "EXTREME GREED", "Mean-reversion risk elevated; consider trimming high-beta longs."
    elif score >= 55:
        label, implication = "GREED", "Momentum environment; stay long but tighten stops."
    elif score >= 45:
        label, implication = "NEUTRAL", "Balanced positioning; wait for directional catalyst."
    elif score >= 25:
        label, implication = "FEAR", "Accumulation opportunity in quality names; size cautiously."
    else:
        label, implication = "EXTREME FEAR", "Capitulation zone; potential contrarian buy signal on confirmation."

    prompt = (
        f"Fear & Greed composite: {score:.0f}/100 ({label}). "
        f"Components — Volatility: {fg_data.get('volatility', 50):.0f}, "
        f"Credit/Rates: {fg_data.get('credit_rates', 50):.0f}, "
        f"Breadth: {fg_data.get('breadth', 50):.0f}, "
        f"Cross-Asset: {fg_data.get('cross_asset', 50):.0f}. "
        f"VIX: {fg_data.get('vix', 18):.1f}, 10-2 spread: {fg_data.get('spread_10_2', 0):+.2f}%. "
        "In 2 concise sentences explain what this reading means for a long-only US equity portfolio "
        "and the highest-priority action. End with 🟡 MEDIUM confidence."
    )
    result = _call_claude(prompt, model=MODEL_ANALYSIS, category="macro_analysis")
    if not result:
        result = f"**{label}** ({score:.0f}/100) — {implication} 🟡 MEDIUM confidence (inferred from component data)."

    _set(cache_key, result)
    return result


# ── News & impact analysis ────────────────────────────────────────────────

_PLACEHOLDER_HEADLINES = [
    {
        "headline": "Fed holds rates steady, signals 2 cuts possible in 2025",
        "source": "Reuters", "time": "2h ago",
        "tickers": ["MSFT", "NVDA", "AAPL"],
        "impact": "Positive for growth equities — lower discount rate benefits high-multiple tech.",
        "impact_level": "POSITIVE", "confidence": "🟡 MEDIUM",
    },
    {
        "headline": "NVDA raises guidance on AI data center demand surge",
        "source": "Bloomberg", "time": "3h ago",
        "tickers": ["NVDA"],
        "impact": "Confirms AI capex cycle intact. Watch fwd P/E re-rating; strong buy below 22x.",
        "impact_level": "POSITIVE", "confidence": "🟢 HIGH",
    },
    {
        "headline": "China export restrictions on rare earth minerals widened",
        "source": "WSJ", "time": "5h ago",
        "tickers": ["NVDA", "AAPL", "TSLA"],
        "impact": "Supply chain headwind for semis and EV. Tail risk for NVDA supply, AAPL manufacturing.",
        "impact_level": "NEGATIVE", "confidence": "🟡 MEDIUM",
    },
    {
        "headline": "Amazon AWS market share gains accelerate in Q1",
        "source": "Financial Times", "time": "6h ago",
        "tickers": ["AMZN"],
        "impact": "Cloud revenue beat expectations. Supports AMZN thesis; accumulate on PEG < 1.5.",
        "impact_level": "POSITIVE", "confidence": "🟡 MEDIUM",
    },
    {
        "headline": "UnitedHealth probe widens — DOJ antitrust focus on provider mergers",
        "source": "Politico", "time": "1d ago",
        "tickers": ["UNH"],
        "impact": "Regulatory overhang increases. Monitor for multiple compression; sizing risk elevated.",
        "impact_level": "NEGATIVE", "confidence": "🔴 UNVALIDATED",
    },
    {
        "headline": "10-year Treasury yield climbs to 4.7% on strong jobs data",
        "source": "CNBC", "time": "4h ago",
        "tickers": ["O", "TLT", "VTI"],
        "impact": "Rate-sensitive REITs under pressure. O yield watch: accumulate when > 5.5%.",
        "impact_level": "NEGATIVE", "confidence": "🟢 HIGH",
    },
]


def get_news_analysis(tickers: list) -> list:
    """Return news headlines with portfolio impact. Uses Claude + web_search when available."""
    cache_key = "news_analysis"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    client = get_client()
    if client:
        ticker_str = ", ".join(tickers)
        ai_ctx = _build_ai_context()
        ctx_block = f"\n\nPortfolio context (use to calibrate impact assessments):\n{ai_ctx}" if ai_ctx else ""

        prompt = f"""Search for the 5 most important financial news stories from the past 24 hours
affecting these portfolio holdings: {ticker_str}.{ctx_block}

For each story return a JSON array with fields:
- headline: string
- source: string
- time: string (e.g. "2h ago")
- tickers: list of affected tickers from portfolio
- impact: 1-2 sentence impact analysis
- impact_level: "POSITIVE", "NEGATIVE", or "NEUTRAL"
- confidence: one of "🟢 HIGH", "🟡 MEDIUM", "🔴 UNVALIDATED"

Return only valid JSON array, no other text."""

        raw = _call_claude(prompt, model=MODEL_ANALYSIS, use_search=True, category="news",
                           max_tokens=2000)
        try:
            import re as _re
            clean = _re.sub(r"```(?:json)?\s*", "", raw).strip()
            start = clean.find("[")
            end = clean.rfind("]") + 1
            if start != -1 and end > start:
                news = json.loads(clean[start:end])
                _set(cache_key, news)
                return news
        except Exception:
            pass

    return _PLACEHOLDER_HEADLINES


# ── Trade idea generation ─────────────────────────────────────────────────

_REASONING_TRACE_SYSTEM = """
=== REASONING TRACE REQUIREMENTS ===

Every idea you generate MUST populate the full reasoning trace schema.
Incomplete traces are rejected. You cannot omit any required field.

Required fields inside reasoning_trace:
- regime_gate (current regime, congruence, confidence emoji)
- setup_trigger (specific falsifiable condition with current_value and threshold)
- evidence_stack (≥3 evidence items with weights summing to ~1.0)
- disconfirming_evidence (≥2 items with severity: "low"/"moderate"/"high")
- base_rate (precedent_n + precedent_wr OR explicit note: "No precedent in journal")
- alternatives_considered (≥1 alternative with rejected_because)
- kill_criteria (≥2 market-based thesis invalidation strings, NOT price stops)
- catalyst_path (expected_holding_period_days, resolution_catalyst, monitoring_cadence)
- priors (prior_probability_win AND posterior_after_evidence as decimals 0–1)

If you cannot generate ≥2 disconfirmers, skip the idea and note the reason.

prior_probability_win: base rate for this setup type BEFORE evaluating current specifics.
posterior_after_evidence: Bayesian update after integrating current setup evidence.
information_value = posterior - prior. If > 0.20, be prepared to defend it.
"""


def _build_placeholder_trace(
    ticker: str, regime: str, entry: float, target: float, stop: float
) -> dict:
    """Return a valid placeholder reasoning trace for offline/fallback mode."""
    upside_pct = (target - entry) / entry * 100 if entry else 0
    return {
        "regime_gate": {
            "current_regime": regime,
            "regime_score": 55,
            "congruence": "congruent",
            "override_justification": None,
            "confidence": "🟡",
        },
        "setup_trigger": {
            "condition": f"{ticker} near accumulation anchor",
            "current_value": round(entry, 2),
            "threshold": round(entry * 1.01, 2),
            "falsifiable": True,
            "confidence": "🟡",
        },
        "evidence_stack": [
            {"claim": f"Fundamental valuation implies {upside_pct:.1f}% upside to target", "weight": 0.40, "confidence": "🟡"},
            {"claim": "Sector momentum constructive relative to SPX", "weight": 0.30, "confidence": "🟡"},
            {"claim": "Macro regime supports risk-taking at current vol levels", "weight": 0.30, "confidence": "🟡"},
        ],
        "disconfirming_evidence": [
            {"claim": "HYG testing 20SMA — credit stress signal", "severity": "moderate", "confidence": "🟡"},
            {"claim": "VIX term structure flattening — uncertainty rising", "severity": "moderate", "confidence": "🟡"},
        ],
        "base_rate": {
            "precedent_n": 0,
            "note": "No precedent in journal. Confidence capped at MEDIUM.",
        },
        "alternatives_considered": [
            {"ticker": "SPY", "rejected_because": "Less upside than single-name thesis; prefer specific catalyst"},
        ],
        "kill_criteria": [
            "HYG breaks 20SMA with volume",
            "VIX > 30",
        ],
        "catalyst_path": {
            "expected_holding_period_days": 45,
            "resolution_catalyst": "Next quarterly earnings",
            "monitoring_cadence": "weekly",
        },
        "priors": {
            "prior_probability_win": 0.52,
            "posterior_after_evidence": 0.60,
            "information_value": 0.08,
        },
    }


def _build_placeholder_ideas() -> list:
    """
    Build placeholder trade ideas using live prices from yfinance.
    Targets and stops are derived as fixed percentages from the current price
    so the cards never show stale hardcoded levels.
    """
    from engine.data_fetcher import fetch_prices  # local import avoids load-time coupling
    prices = fetch_prices(["NVDA", "O", "XLV"])

    nvda  = prices.get("NVDA", 875.0)
    o_px  = prices.get("O",    53.0)
    xlv   = prices.get("XLV",  148.0)

    nvda_tgt  = round(nvda  * 1.20, 2)
    nvda_stop = round(nvda  * 0.90, 2)
    o_tgt  = round(o_px * 1.14, 2)
    o_stop = round(o_px * 0.93, 2)
    xlv_tgt  = round(xlv * 1.10, 2)
    xlv_stop = round(xlv * 0.95, 2)

    return [
        {
            "ticker":    "NVDA",
            "direction": "LONG",
            "type":      "equity",
            "entry":     nvda,
            "target":    nvda_tgt,
            "stop":      nvda_stop,
            "timeframe": "4-8 weeks",
            "reasoning": (
                f"AI data center capex cycle intact per hyperscaler capex guidance. "
                f"NVDA at ${nvda:.2f} — accumulate below 22x fwd P/E. "
                f"Target ${nvda_tgt:.2f} (+20%), stop ${nvda_stop:.2f} (-10%)."
            ),
            "regime":     "NEUTRAL",
            "confidence": "🟡 MEDIUM",
            "sizing":     "1/2 position (MEDIUM confidence rule)",
            "risk":       "China export restrictions, demand pull-forward risk",
            "reasoning_trace": _build_placeholder_trace("NVDA", "NEUTRAL", nvda, nvda_tgt, nvda_stop),
        },
        {
            "ticker":    "O",
            "direction": "LONG",
            "type":      "equity",
            "entry":     o_px,
            "target":    o_tgt,
            "stop":      o_stop,
            "timeframe": "3-6 months",
            "reasoning": (
                f"Realty Income at ${o_px:.2f} — yield approaching 5.5% accumulate threshold. "
                f"Target ${o_tgt:.2f} (+14%), stop ${o_stop:.2f} (-7%)."
            ),
            "regime":     "NEUTRAL",
            "confidence": "🟡 MEDIUM",
            "sizing":     "1/2 position (MEDIUM confidence rule)",
            "risk":       "Higher-for-longer rate scenario, credit spread widening",
            "reasoning_trace": _build_placeholder_trace("O", "NEUTRAL", o_px, o_tgt, o_stop),
        },
        {
            "ticker":    "XLV",
            "direction": "LONG",
            "type":      "etf",
            "entry":     xlv,
            "target":    xlv_tgt,
            "stop":      xlv_stop,
            "timeframe": "6-12 weeks",
            "reasoning": (
                f"Healthcare sector at ${xlv:.2f} — lagging SPX YTD. "
                f"XLV diversified exposure avoids single-name regulatory risk. "
                f"Target ${xlv_tgt:.2f} (+10%), stop ${xlv_stop:.2f} (-5%)."
            ),
            "regime":     "CAUTION",
            "confidence": "🔴 UNVALIDATED",
            "sizing":     "1/3 position (UNVALIDATED — never full size)",
            "risk":       "Policy/drug pricing risk, UNH contagion to sector",
            "reasoning_trace": _build_placeholder_trace("XLV", "CAUTION", xlv, xlv_tgt, xlv_stop),
        },
    ]


def generate_trade_ideas(portfolio_df, macro_data: dict, fg_score: float) -> list:
    """Generate 2-3 trade ideas with full reasoning traces using Claude or placeholder."""
    from engine.reasoning_validator import (
        reasoning_completeness_check, validate_disconfirmers, IdeaRejected,
    )

    vix = macro_data.get("VIX", 18)
    regime_info = detect_regime(vix, macro_data.get("spread_10_2", 0), fg_score)
    regime = regime_info["regime"]

    cache_key = f"trade_ideas_{regime}_{fg_score:.0f}"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    client = get_client()
    if client:
        holdings = ", ".join(portfolio_df["ticker"].tolist()) if portfolio_df is not None else "AAPL,MSFT,NVDA,AMZN"
        spread = macro_data.get("spread_10_2", 0)
        y10 = macro_data.get("yield_10y", 4.5)
        ai_ctx = _build_ai_context()
        ctx_block = f"\n\nPortfolio AI Context (apply validated signals and calibration corrections):\n{ai_ctx}" if ai_ctx else ""

        base_prompt = f"""You are a quantitative portfolio manager. Generate 2-3 trade ideas given current conditions.

Market Regime: {regime}
VIX: {vix:.1f} | 10Y Yield: {y10:.2f}% | 10-2 Spread: {spread:+.2f}% | Fear&Greed: {fg_score:.0f}/100
Current Holdings: {holdings}{ctx_block}

Position sizing rules:
- Max single-name equity: 15% of portfolio
- HIGH confidence = full size | MEDIUM = 2/3 size | LOW/UNVALIDATED = 1/3 size
- NEVER full-size on UNVALIDATED pattern
- Apply any validated signals above as confirmed rules when generating ideas

Return a JSON array. Each element MUST have these top-level fields:
  ticker, direction (LONG/SHORT), type (equity/options/etf),
  entry (float), target (float), stop (float), timeframe (string),
  reasoning (1-2 sentence summary), regime (string),
  confidence (one of: "🟢 HIGH", "🟡 MEDIUM", "🔴 UNVALIDATED"),
  sizing (string), risk (string),
  reasoning_trace (object — see required schema below)

reasoning_trace schema (ALL fields required):
{{
  "regime_gate": {{"current_regime": str, "regime_score": int, "congruence": str, "override_justification": null|str, "confidence": "🟢"|"🟡"|"🔴"}},
  "setup_trigger": {{"condition": str, "current_value": float, "threshold": float, "falsifiable": bool, "confidence": "🟢"|"🟡"|"🔴"}},
  "evidence_stack": [{{"claim": str, "weight": float, "confidence": "🟢"|"🟡"|"🔴"}}],
  "disconfirming_evidence": [{{"claim": str, "severity": "low"|"moderate"|"high", "confidence": "🟢"|"🟡"|"🔴"}}],
  "base_rate": {{"precedent_n": int, "precedent_wr": float, "precedent_source": str, "source_ids": []}} OR {{"precedent_n": 0, "note": "No precedent in journal. Confidence capped at MEDIUM."}},
  "alternatives_considered": [{{"ticker": str, "rejected_because": str}}],
  "kill_criteria": [str, str],
  "catalyst_path": {{"expected_holding_period_days": int, "resolution_catalyst": str, "monitoring_cadence": str}},
  "priors": {{"prior_probability_win": float, "posterior_after_evidence": float, "information_value": float}}
}}

evidence_stack weights must sum to ~1.0. Include ≥3 evidence items.
disconfirming_evidence must include ≥2 items. kill_criteria must include ≥2 market-based conditions (NOT price stops).

Return only valid JSON array, no other text.
{_REASONING_TRACE_SYSTEM}"""

        last_failures = ""
        for attempt in range(2):
            retry_note = ""
            if attempt == 1 and last_failures:
                retry_note = (
                    f"\n\nPREVIOUS ATTEMPT REJECTED for these reasons: {last_failures}\n"
                    "Fix ALL issues in this regeneration. Do not omit any required field."
                )

            raw = _call_claude(
                base_prompt + retry_note,
                model=MODEL_DEEP,
                use_search=True,
                max_tokens=4096,
                category="trade_ideas",
            )
            try:
                import re as _re
                clean = _re.sub(r"```(?:json)?\s*", "", raw).strip()
                start = clean.find("[")
                end = clean.rfind("]") + 1
                if start == -1 or end <= start:
                    continue
                ideas_raw = json.loads(clean[start:end])
            except Exception:
                continue

            validated = []
            failures_this_round = []
            for idea in ideas_raw:
                trace = idea.get("reasoning_trace", {})
                try:
                    trace = reasoning_completeness_check(trace)
                    trace = validate_disconfirmers(trace)
                    # Compute information_value if not provided
                    priors = trace.get("priors", {})
                    prior = priors.get("prior_probability_win", 0)
                    posterior = priors.get("posterior_after_evidence", 0)
                    priors["information_value"] = round(posterior - prior, 4)
                    trace["priors"] = priors
                    idea["reasoning_trace"] = trace
                    validated.append(idea)
                except IdeaRejected as e:
                    failures_this_round.extend(e.reasons)

            if validated:
                _set(cache_key, validated)
                return validated

            last_failures = "; ".join(failures_this_round)

    return _build_placeholder_ideas()


# ── Sector rotation narrative ─────────────────────────────────────────────

def analyze_sector_rotation(sector_df) -> str:
    # Haiku: fast summary of structured sector performance data
    cache_key = "sector_rotation"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    if sector_df is not None and not sector_df.empty:
        top = sector_df.nlargest(3, "chg_1m")[["sector", "chg_1m"]].values.tolist()
        bot = sector_df.nsmallest(3, "chg_1m")[["sector", "chg_1m"]].values.tolist()
        top_str = ", ".join([f"{s} ({c:+.1f}%)" for s, c in top])
        bot_str = ", ".join([f"{s} ({c:+.1f}%)" for s, c in bot])
    else:
        top_str = "Technology (+4.2%), Industrials (+2.1%), Financials (+1.8%)"
        bot_str = "Real Estate (-3.1%), Utilities (-2.4%), Consumer Staples (-1.2%)"

    prompt = (
        f"Sector rotation data — Leaders: {top_str} | Laggards: {bot_str}. "
        "In 2 sentences identify the macro narrative (e.g. risk-on, defensive rotation, rate sensitivity) "
        "and what it implies for portfolio positioning. Add confidence tags (🟡 MEDIUM)."
    )
    result = _call_claude(prompt, model=MODEL_FAST, category="macro_analysis")
    if not result:
        result = (
            f"Sector leadership in {top_str} signals risk-on positioning with cyclical outperformance. 🟡 MEDIUM\n"
            f"Laggards ({bot_str}) reflect rate sensitivity and defensive rotation — typical late-cycle pattern. 🟡 MEDIUM"
        )
    _set(cache_key, result)
    return result


# ── Watchlist notes ───────────────────────────────────────────────────────

_WATCHLIST_FALLBACK = {
    "MC.PA": "LVMH benefiting from China luxury demand recovery. Watch EUR/USD. 🟡 MEDIUM",
    "BX":    "Private credit expansion; beneficiary of higher-for-longer rates. 🟡 MEDIUM",
    "SMH":   "Semiconductor proxy — tracks NVDA/AMAT cycle. High beta AI play. 🟢 HIGH",
    "IWM":   "Russell 2000 underperforming — small-caps sensitive to credit/rates. 🟢 HIGH",
    "TLT":   "Duration risk; inverse of yield direction. Fed pivot = strong rally. 🟢 HIGH",
    "GLD":   "Geopolitical/inflation hedge; CBs buying. Neutral allocation. 🟡 MEDIUM",
    "HYG":   "Credit stress barometer — watch spread widening for risk-off signal. 🟢 HIGH",
}


def analyze_watchlist(watchlist_df) -> dict:
    # Haiku: one-liner per ticker summarizing price action vs context
    cache_key = "watchlist_notes"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    client = get_client()
    if client is None or watchlist_df is None or watchlist_df.empty:
        _set(cache_key, _WATCHLIST_FALLBACK)
        return _WATCHLIST_FALLBACK

    rows_str = "\n".join(
        f"- {row['ticker']} ({row.get('name', row['ticker'])}): "
        f"${row['price']:.2f}, 1D {row['chg_1d']:+.2f}%, 1M {row['chg_1m']:+.2f}%, "
        f"vs 200SMA {((row['price']/row['sma200']-1)*100) if row.get('sma200') else 0:+.1f}%"
        for _, row in watchlist_df.iterrows()
    )
    prompt = (
        f"Watchlist price data:\n{rows_str}\n\n"
        "Return a JSON object where each key is a ticker and the value is a single-sentence "
        "note (max 15 words) on price action + relevance to a US equity portfolio. "
        "Append 🟡 MEDIUM or 🟢 HIGH confidence tag to each note. "
        "Return only valid JSON, no other text."
    )
    raw = _call_claude(prompt, model=MODEL_FAST, max_tokens=512, category="macro_analysis")
    try:
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start != -1 and end > start:
            notes = json.loads(raw[start:end])
            # Fill any missing tickers with fallback
            for ticker, fallback_note in _WATCHLIST_FALLBACK.items():
                notes.setdefault(ticker, fallback_note)
            _set(cache_key, notes)
            return notes
    except Exception:
        pass

    _set(cache_key, _WATCHLIST_FALLBACK)
    return _WATCHLIST_FALLBACK


# ── Natural language query ────────────────────────────────────────────────

def answer_query(question: str, context: dict) -> str:
    cache_key = f"query_{hash(question)}"
    if _is_fresh(cache_key):
        return _ai_cache[cache_key]

    macro = context.get("macro", {})
    fg = context.get("fg_score", 50)
    regime = context.get("regime", "NEUTRAL")
    portfolio_summary = context.get("portfolio_summary", "")

    ai_ctx = _build_ai_context()
    ctx_section = f"\n\nPortfolio context (validated signals, recent trades, calibration):\n{ai_ctx}" if ai_ctx else ""

    system = f"""You are Alpha Terminal's AI analyst. Answer questions about the user's portfolio
and market conditions. Be concise (3-5 sentences max). Ground answers in the dashboard data provided.
Apply any validated signals in the context as confirmed rules. Always end with a confidence tag:
🟢 HIGH (live data), 🟡 MEDIUM (inferred), or 🔴 UNVALIDATED (hypothesis).{ctx_section}"""

    prompt = f"""Dashboard context:
- Regime: {regime}
- VIX: {macro.get('VIX', 'N/A')} | 10Y Yield: {macro.get('yield_10y', 'N/A')}% | F&G Score: {fg:.0f}/100
- Portfolio: {portfolio_summary}

User question: {question}"""

    result = _call_claude(prompt, system=system, model=MODEL_ANALYSIS, category="query")
    if not result:
        result = f"Unable to process query — AI engine unavailable. Please set ANTHROPIC_API_KEY. Current regime: {regime}, VIX: {macro.get('VIX', 'N/A')}, F&G: {fg:.0f}/100. 🔴 UNVALIDATED"

    _set(cache_key, result)
    return result


# ── Post-Mortem generation ────────────────────────────────────────────────

def generate_post_mortem(trade: dict) -> list:
    """Generate AI post-mortem for a closed trade.

    Returns list of {text, test} hypothesis dicts (first entry is [PM-SUMMARY]),
    or [] if AI is unavailable.
    """
    client = get_client()
    if not client:
        return []

    ticker       = trade.get("ticker", "?")
    direction    = trade.get("direction", "?")
    entry        = trade.get("entry") or 0
    target       = trade.get("target") or 0
    stop         = trade.get("stop") or 0
    regime       = trade.get("regime", "?")
    confidence   = trade.get("confidence", "?")
    reasoning    = trade.get("reasoning") or "No original thesis recorded."
    actual_pl    = trade.get("actual_pl") or 0
    outcome_notes = trade.get("outcome_notes") or "No notes."
    pl_label     = "✅ Winner" if float(actual_pl) > 0 else "❌ Loser"

    prompt = f"""You are a quantitative analyst performing a structured post-mortem on a completed trade.

TRADE RECORD:
Ticker: {ticker} | Direction: {direction}
Entry: ${entry} | Target: ${target} | Stop: ${stop}
Regime at entry: {regime} | Confidence level: {confidence}
Original Thesis: {reasoning}
Outcome: {pl_label} | P&L: ${float(actual_pl):+,.0f}
Outcome Notes: {outcome_notes}

Return ONLY valid JSON in this exact format (no other text):
{{
  "summary": "2-3 sentence post-mortem: what happened and what drove the outcome",
  "hypotheses": [
    {{"text": "Competing hypothesis 1 explaining the outcome 🔴 UNVALIDATED", "test": "Specific backtest: time period, entry/exit rules, metric to measure"}},
    {{"text": "Competing hypothesis 2 explaining the outcome 🔴 UNVALIDATED", "test": "Specific backtest: time period, entry/exit rules, metric to measure"}},
    {{"text": "Competing hypothesis 3 explaining the outcome 🔴 UNVALIDATED", "test": "Specific backtest: time period, entry/exit rules, metric to measure"}}
  ]
}}

Rules: hypotheses must be COMPETING (not all confirming same narrative); each test must be actionable."""

    raw = _call_claude(prompt, model=MODEL_DEEP, max_tokens=1500, category="post_mortem")
    try:
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start != -1 and end > start:
            data = json.loads(raw[start:end])
            hypotheses = data.get("hypotheses", [])
            summary = data.get("summary", "")
            if summary:
                hypotheses = [{"text": f"[PM-SUMMARY] {summary}", "test": ""}] + hypotheses
            return hypotheses
    except Exception:
        pass
    return []
