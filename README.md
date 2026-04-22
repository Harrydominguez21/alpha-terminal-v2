# ALPHA TERMINAL v2

AI-Powered Quantitative Research & Trading Command Center

## Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure API keys
cp .env.example .env
# Edit .env and add your keys:
#   ANTHROPIC_API_KEY=sk-ant-...
#   FRED_API_KEY=your_fred_key

# 3. Run
streamlit run app.py
```

## API Keys

| Service | Get Key | Required? |
|---------|---------|-----------|
| Anthropic | https://console.anthropic.com | Optional (AI features) |
| FRED (St. Louis Fed) | https://fred.stlouisfed.org/docs/api/api_key.html | Optional (live yields) |

The app runs fully without API keys using realistic placeholder data.

## Modules

1. **Alert Banner** — Regime detection with confidence tags
2. **Portfolio Command Center** — P&L table with AI signals & valuation anchors
3. **Portfolio Risk Analytics** — Concentration, correlation, beta, stress scenarios
4. **Fear & Greed Composite** — Proprietary 0-100 gauge (4 components)
5. **Macro Dashboard** — VIX, yields, DXY, HYG, GLD with AI interpretation
6. **Earnings & Economic Calendar** — Portfolio earnings + macro events + Fed Watch
7. **AI News Analyst** — Headlines with portfolio impact analysis
8. **Trade Idea Engine** — AI-generated ideas with entry/target/stop + journal logging
9. **Sector Flows & Rotation** — 11 sector ETFs with rotation signals
10. **Watchlist** — LVMH, BX, SMH, IWM, TLT, GLD, HYG with AI notes
11. **Alpha Lab** — Journal, Post-Mortem, Research Queue, Validated Signals, AI Calibration
12. **Natural Language Query** — Ask questions about your portfolio in plain English

## Confidence Framework

- 🟢 **HIGH** — Live data feed
- 🟡 **MEDIUM** — Inferred from verified data
- 🔴 **UNVALIDATED** — Hypothesis not yet tested
- ✅ **VALIDATED** — Passed p < 0.05 statistical testing

Every AI claim carries a confidence tag. Trade idea confidence = lowest confidence of any input.

## Database

SQLite database (`alpha_terminal.db`) auto-initializes on first run with default positions.

Tables: `positions`, `trade_journal`, `hypotheses`, `validated_signals`

## Position Sizing Rules

- Max single-name equity: **15%**
- Max options risk per idea: **2%** of portfolio
- Max futures risk per trade: **1%** of portfolio
- 🟢 HIGH = full size | 🟡 MEDIUM = 2/3 | 🔴 UNVALIDATED = 1/3
- **NEVER full-size on UNVALIDATED pattern**

---

*Not financial advice. All signals require independent validation.*
