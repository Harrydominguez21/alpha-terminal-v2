# ALPHA TERMINAL v2 — BUILD LOG

## Packet 03 — Complete
**Date:** 2026-04-22

### Summary
Autonomy Foundations infrastructure packet. Three major systems added: Data Quality Layer (multi-source price cross-checking with quarantine), Analyst Foundation (quant/technical/fundamental vocabulary layer), and Budget Governor (Claude API cost tracking with tier-based throttling). Stub schemas for Packets 04/05/06 added. Meta-reasoning vocabulary injected into every AI call. App verified clean.

---

## Systems Delivered

### PART 1 — Data Quality Layer (`data_quality/`) ✅
- `quality_layer.py` — `DataQualityLayer` class: `get_price(ticker, date)` with yfinance primary, Stooq cross-check on active positions + random 5% sample, Alpha Vantage median resolver
- `_resolve_discrepancy()` — AV budget → median of 3; else conservative (min long/max short); logs alert
- `_should_crosscheck()` — triggers on: active position, random 5% sample (corporate action / gap / illiquid left as future extension)
- `sources.py` — `fetch_yfinance`, `fetch_stooq`, `fetch_alpha_vantage_price`, `fetch_edgar_filings` — all return None on failure
- `quarantine.py` — `QuarantineManager`: auto-quarantine on >3 discrepancies in 30-day rolling window; auto-clear after 14 days zero discrepancies
- `budget.py` — `AlphaVantageBudget`: 25 req/day hard limit tracked in `api_spend_log` SQLite table

### PART 2 — Analyst Foundation (`analyst_foundation/`) ✅
- `quant_features.py` — `compute_all_quant_features`: Hurst (R/S), Shannon entropy (21/63/252d), Permutation entropy (Bandt-Pompe m=3), Ornstein-Uhlenbeck half-life, realized vol, skew, kurtosis, autocorrelation lag-1. NotImplemented placeholders: implied vol ratio, eigenvalue concentration, cross-asset correlation stability, beta regime dependence
- `technical_features.py` — `compute_all_technical_features`: price vs 20/50/200 SMA, RSI-14, relative strength vs SPY, volume vs 20d avg, momentum persistence, 52w high/low distance, ATR-14, Bollinger position. NotImplemented: breadth/advance-decline, pct stocks above 200 SMA
- `fundamental/ratios.py` — `compute_basic_ratios`: forward PE, PEG, EV/EBITDA, P/B, P/S, FCF yield, dividend yield, revenue growth YoY, gross margin — all from yfinance .info, None on missing
- `fundamental/valuation.py` — `compute_dcf`, `reverse_dcf` (scipy.optimize.brentq), `compute_comps`, `sum_of_parts`
- `fundamental/quality_scores.py` — `piotroski_f_score` (9-criteria), `altman_z_score` (5-factor), `beneish_m_score` (8-variable single-period approx), `accruals_ratio`, `dupont_decomposition`
- `fundamental/statement_analysis.py` — `analyze_statements`: revenue trend (QoQ/YoY/3yr CAGR/deceleration), margin trend, cash flow quality (FCF conversion, capex intensity), balance sheet health (current ratio, debt/EBITDA, interest coverage), common-size (COGS%, SG&A%, R&D%)
- `fundamental/sector_dispatch.py` — `compute_sector_specific_metrics`: routes by sector (REIT FFO approx, Financial NIM/ROE, Tech R&D%/Rule-of-40, Healthcare R&D%, Consumer inventory turns, Energy margins)
- `fundamental/catalysts.py` — `compute_catalyst_proximity`: next earnings date, guidance beat/miss history, analyst recommendation mean + count, ex-dividend date
- `fundamental/data_sources.py` — `fetch_fundamental_data` (yfinance primary + AV OVERVIEW fallback), `fetch_edgar_company_facts` (XBRL CIK lookup + facts endpoint, User-Agent: AlphaTerminal)
- `__init__.py` — `assemble_ai_context(active_tickers, prices_dict)`: assembles full feature dict per ticker; all failures return None, never crash

### PART 3 — Budget Governor (`engine/budget_governor.py`) ✅
- `BudgetGovernor` class with `monthly_ceiling=$60.00`
- `call_claude(model, messages, category, **kwargs)` — estimates cost → tier → applies savings → API call → records actual spend
- Tiers: GREEN < $40 | YELLOW $40-50 (reduce max_tokens 20%) | ORANGE $50-58 (downgrade to Haiku non-critical) | RED $58+ (skip non-critical calls)
- Critical categories: `trade_ideas`, `query` — kept even at RED tier
- `MODEL_PRICING` for Haiku/Sonnet/Opus with input/output/cache_read rates
- `_record_spend()` — writes to `api_spend_log` with input/output/cached tokens and calculated cost
- `get_mtd_summary()` — returns spend, ceiling, tier, pct_used, projection, remaining
- Wired into `engine/ai_engine.py` as module-level singleton; all `_call_claude()` calls now route through it with category strings: `trade_ideas`, `macro_analysis`, `news`, `post_mortem`, `query`

### Dashboard: Budget Status ✅
- Sidebar: tier badge (🟢/🟡/🟠/🔴), MTD spend vs ceiling, %, projected, remaining
- RED tier: `st.error("⛔ BUDGET CEILING REACHED...")`
- ORANGE tier: `st.warning("🟠 BUDGET DEFENSIVE MODE...")`

### Meta-Reasoning Vocabulary ✅
- Appended to `_build_ai_context()` output on every AI call
- Known biases: recency, narrative fallacy, confirmation, base rate neglect, survivorship, regime blindness
- Epistemic rules: correlation ≠ causation, regime validation, p-value vs effect size, falsifiability
- Instructions: cite feature names, flag bias risks explicitly

---

## DB Migrations Added (Packet 03)
- `CREATE TABLE data_quality_alerts (id, date, ticker, source_prices_json, resolved_price, discrepancy_pct, severity)`
- `CREATE INDEX idx_dqa_ticker_date ON data_quality_alerts(ticker, date)`
- `CREATE TABLE ticker_quarantine (ticker PK, quarantined_at, reason, cleared_at)`
- `CREATE TABLE api_spend_log (id, timestamp, model, category, input_tokens, output_tokens, cached_tokens, calculated_cost)`
- `CREATE INDEX idx_spend_month, idx_spend_category ON api_spend_log`
- `CREATE TABLE budget_overrides (id, timestamp, amount_added, reason)`

## DB Stub Schemas Added (Packets 04/05/06)
- `posteriors` — Bayesian prior/posterior storage keyed by (setup_type, regime, confidence_level)
- `calibrator_versions` — Calibration model versioning with Brier score
- `drift_state` — Rolling WR, excess return, Brier, mode tracking
- `paper_trades` — Full paper trade lifecycle with MAE/MFE, baseline, excess return, tier
- `tier_state` — Bandit arm state per arm_id with Wilson CI bounds
- `context_assembly_log` — Context inclusion audit trail

## New Packages
- `pandas-datareader>=0.10.0` — Stooq data source
- `alpha_vantage>=2.3.1` — AV TIME_SERIES_DAILY

## Environment
- `ALPHA_VANTAGE_API_KEY=J9PJYE9FHZZIKU06` added to `.env`
- SEC EDGAR User-Agent: `AlphaTerminal harrydominguez21@gmail.com`

---

## Packet 02 — Complete
**Date:** 2026-04-21

### Summary
Reasoning Transparency layer added. Every AI trade idea now generates a full auditable reasoning trace with disconfirming evidence, kill criteria, base rates, and prior/posterior probabilities. App verified to start cleanly.

---

## Upgrades Delivered

### UPGRADE 4 — Structured Reasoning Trace ✅
- Every trade idea now carries a `reasoning_trace` JSON object with 9 required fields: regime_gate, setup_trigger, evidence_stack, disconfirming_evidence, base_rate, alternatives_considered, kill_criteria, catalyst_path, priors
- `modules/trade_ideas.py` renders each trace node as a collapsible `st.expander`
- Each node has a "🔬 Challenge this node" button that opens an inline Claude Sonnet (MODEL_ANALYSIS) mini-chat
- Full JSON saved to `trade_journal.reasoning_trace_json` on "Log to Journal"

### UPGRADE 5 — Mandatory Disconfirming Evidence ✅
- `engine/reasoning_validator.py` → `validate_disconfirmers()` enforces ≥2 disconfirmers
- 1 HIGH-severity disconfirmer → confidence_downgrade flag + "⬇️ DOWNGRADED" badge on card
- 2+ HIGH-severity disconfirmers → `IdeaRejected` raised, one regeneration attempt
- All rejections logged to `idea_rejections` table

### UPGRADE 6 — Kill Criteria (Pre-Registered Thesis Invalidation) ✅
- `engine/reasoning_validator.py` → `criterion_fires()` auto-evaluates VIX-threshold criteria
- `check_kill_criteria_daily()` checks all open trades; called at trade_ideas page render
- Fired criteria show ⚠️ THESIS INVALIDATED banners with [Review] / [Ignore] buttons
- `kill_criteria_log` table stores all criteria and fired status
- Kill criteria auto-logged from trace when trade is saved to journal

### UPGRADE 7 — Prior → Posterior + Brier Scoring ✅
- AI provides `prior_probability_win`, `posterior_after_evidence`, `information_value` per idea
- Delta > 0.20 triggers a warning in the Priors node expander
- `engine/reasoning_validator.py` → `compute_brier_score()` computes score on trade close
- `alpha_lab.py` Tab 1: Brier score computed and stored in `trade_journal.brier_score` on close
- `alpha_lab.py` Tab 2: Brier score displayed per closed trade; kill criteria log shown per trade

### UPGRADE 19 — Reasoning Completeness Check ✅
- `reasoning_completeness_check()` validates all 9 required fields before any idea is displayed
- Missing fields or constraint violations raise `IdeaRejected` with failure list
- `generate_trade_ideas()` in `ai_engine.py` retries once with explicit failure feedback
- All rejections persisted to `idea_rejections` table

### New: Calibration Monitor ✅
- `modules/calibration_monitor.py` → reliability diagram (Plotly scatter + 45° reference line)
- Bucketed by posterior probability (0-20%, 20-40%, 40-60%, 60-80%, 80-100%)
- Rolling 30-trade Brier score chart with reference lines at 0.10 (good) and 0.25 (random)
- Accessible as "📊 Calibration Monitor" tab in Alpha Lab

---

## DB Migrations Added (Packet 02)
- `trade_journal.reasoning_trace_json TEXT`
- `trade_journal.prior_probability REAL`
- `trade_journal.posterior_probability REAL`
- `trade_journal.brier_score REAL`
- `trade_journal.brier_computed_at TEXT`
- `CREATE TABLE kill_criteria_log (id, trade_id, criterion_text, fired_at, fired_value)`
- `CREATE TABLE idea_rejections (id, timestamp, rejection_reasons, partial_trace_json, regenerated)`

All migrations use `ALTER TABLE ... ADD COLUMN` wrapped in try/except for idempotency.

---

## Packet 01 — Complete
**Date:** 2026-04-21

### Summary
All Packet 01 gaps closed. App verified to start cleanly with `streamlit run app.py`.

---

## Gaps Closed

### GAP 1 — AI System Prompt Injection ✅
- Added `_build_ai_context()` helper in `engine/ai_engine.py`
- Pulls from DB: validated signals (active=1, with rule_text/win_rate/p_value), last 20 trade journal entries (ticker/direction/outcome/confidence/regime/reasoning), calibration summary (win rate by confidence level, directional bias %), active [CALIBRATION] correction notes
- Context block injected into every major AI call: `generate_trade_ideas`, `analyze_macro`, `get_news_analysis`, `answer_query`
- Added `generate_post_mortem()` (Opus) for structured trade post-mortems

### GAP 2 — Alert Banner: Accumulation Zone Logic ✅
- Replaced static regime string in `render_alert_banner()` (app.py) with three-tier dynamic logic:
  1. **CRITICAL (red):** MSFT < $360 | NVDA near cost basis (fwd P/E proxy) | O yield > 5.5% | AAPL < $180 (25x fwd EPS)
  2. **CAUTION (amber):** Any held ticker with earnings within 5 days | QQQ corr > 0.85 | portfolio beta > 1.3
  3. **ALL CLEAR (green):** No flags triggered
- Beta and QQQ correlation use weighted proxy estimates (fast, no historical fetch in banner path)

### GAP 3 — Alpha Lab Post-Mortem: Auto-trigger + Competing Hypotheses ✅
- Tab 1 "Update Trade Outcome": on close, calls `generate_post_mortem()` (Opus)
- Post-mortem JSON includes: summary + 3 competing hypotheses, each tagged 🔴 UNVALIDATED with suggested statistical test
- All items auto-inserted into `hypotheses` table with status=`awaiting`, trade_id linked
- Tab 2 (Post-Mortem): now displays AI-generated summary and competing hypotheses for each closed trade

### GAP 4 — Research Queue: Input Colab Results Form ✅
- Each hypothesis in Tab 3 has a "📊 Input Colab Results" toggle button
- Form fields: n_samples, win_rate %, p_value, ci_lower, ci_upper, effect_size, verdict (VALIDATED/REJECTED/INSUFFICIENT_DATA), rule_text
- On VALIDATED: updates hypothesis status to `validated` + inserts into `validated_signals` table with active=1
- `INSUFFICIENT_DATA` maps to `pending` (stays in queue); `REJECTED` sets status to `rejected`

### GAP 5 — Missing Macro Indicators ✅
- Added CPER (Copper ETF) and EFA (MSCI EAFE) to `fetch_macro_data()` in `data_fetcher.py`
- Computes `copper_gold_ratio = CPER / GLD` (🟡 MEDIUM) and `efa_spy_ratio = EFA / SPY` (🟡 MEDIUM)
- Added two new cards to Macro dashboard: COPPER/GOLD RATIO and EFA/SPY RATIO
- Added HYG 20-day SMA card and expandable price-vs-SMA chart in Macro dashboard

### GAP 6 — Risk Analytics: QQQ Correlation Flag + Sector Stacked Bar ✅
- Computes portfolio weighted daily returns, correlates with QQQ (1Y daily)
- Amber warning if correlation > 0.85; info if 0.70–0.85; green if < 0.70
- Added sector exposure horizontal stacked bar (GICS sector mapping for all 10 portfolio tickers)
- Flags any sector > 50% allocation with amber warning

### GAP 7 — BUILD_LOG.md + Git Init ✅
- This file created at project root
- `git init` + `git add .` + `git commit -m "Packet 01 complete"` executed

---

## Known Issues / Deviations from Spec

- **20% concentration threshold** used (spec referenced 15% in position sizing rules). The 20% limit is used in the Risk Analytics bar chart and alert logic for consistency with existing codebase convention. Position sizing prose still references 15% max single-name equity.
- **Beta/QQQ correlation in alert banner** uses hardcoded proxy values (not live regression) to avoid heavy computation on every page load. Full live regression is available in Risk Analytics (GAP 6).
- **O annual dividend** ($3.08/share) is hardcoded for yield calculation in the alert banner — this should be updated if O changes its dividend.
- **Copper/Gold ratio** uses CPER (copper ETF) vs GLD (gold ETF) as a proxy. This is a price ratio of two ETFs, not a true COMEX copper/gold commodity ratio. Trend direction is accurate; absolute level differs from Bloomberg's commodity ratio.
- Post-mortem AI generation requires Anthropic API key; silently no-ops (no hypotheses created) when offline.

---

## Architecture Notes
- SQLite DB at `alpha_terminal.db` (project root)
- All AI functions gracefully degrade to placeholder data when API key is absent
- `_build_ai_context()` is safe to call even with empty DB (returns `""` on any error)
- `add_hypothesis()` now accepts `status` and `outcome_summary` params (fixes pre-existing bug where `outcome_summary` keyword was passed but not accepted)
