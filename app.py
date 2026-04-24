"""
ALPHA TERMINAL v2 — AI-Powered Quantitative Research & Trading Command Center
"""
import os
import streamlit as st
from dotenv import load_dotenv

load_dotenv(override=True)

# ── Page config (must be first Streamlit call) ──────────────────────────────
st.set_page_config(
    page_title="ALPHA TERMINAL v2",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Custom CSS — Bloomberg dark theme ──────────────────────────────────────
st.markdown("""
<style>
  /* Global dark background */
  .stApp { background-color: #0a0a0f; color: #e8e8e8; }
  .block-container { padding: 1rem 2rem 2rem; max-width: 100%; }

  /* Cards */
  [data-testid="metric-container"] {
    background: #12121a;
    border: 1px solid #1e1e2e;
    border-radius: 8px;
    padding: 12px 16px;
  }
  [data-testid="metric-container"] label { color: #555570 !important; font-size: 11px !important; }
  [data-testid="metric-container"] [data-testid="metric-value"] {
    color: #e8e8e8 !important;
    font-family: 'Courier New', monospace !important;
  }

  /* Tabs */
  .stTabs [data-baseweb="tab-list"] { background: #0a0a0f; border-bottom: 1px solid #1e1e2e; }
  .stTabs [data-baseweb="tab"] { color: #555570; }
  .stTabs [data-baseweb="tab"][aria-selected="true"] { color: #00d4aa; border-bottom: 2px solid #00d4aa; }

  /* DataFrames */
  .stDataFrame { background: #12121a; border: 1px solid #1e1e2e; border-radius: 8px; }
  [data-testid="stDataFrameResizable"] { background: #12121a; }

  /* Headers */
  h1, h2, h3, h4 { color: #e8e8e8 !important; font-family: 'Courier New', monospace; }

  /* Buttons */
  .stButton > button {
    background: #12121a;
    color: #00d4aa;
    border: 1px solid #00d4aa;
    border-radius: 4px;
    font-family: 'Courier New', monospace;
    font-size: 12px;
  }
  .stButton > button:hover {
    background: #00d4aa;
    color: #0a0a0f;
  }

  /* Inputs */
  .stTextInput > div > div > input,
  .stNumberInput > div > div > input,
  .stTextArea > div > div > textarea {
    background: #12121a;
    color: #e8e8e8;
    border: 1px solid #1e1e2e;
    border-radius: 4px;
  }
  .stSelectbox > div > div,
  .stMultiSelect > div > div {
    background: #12121a;
    border: 1px solid #1e1e2e;
  }

  /* Dividers */
  hr { border-color: #1e1e2e; margin: 1.5rem 0; }

  /* Alert / warning / success */
  .stAlert { border-radius: 6px; }

  /* Expander */
  .streamlit-expanderHeader { color: #555570 !important; font-size: 13px !important; }

  /* Sidebar */
  [data-testid="stSidebar"] { background: #0a0a0f; border-right: 1px solid #1e1e2e; }

  /* Spinner */
  .stSpinner > div { border-top-color: #00d4aa !important; }

  /* Caption */
  .stCaption { color: #555570 !important; }

  /* Form submit button */
  [data-testid="baseButton-secondaryFormSubmit"] {
    background: #12121a;
    color: #00d4aa;
    border: 1px solid #00d4aa;
  }

  /* Number formatting */
  .mono { font-family: 'Courier New', monospace; }
</style>
""", unsafe_allow_html=True)

# ── Database init ────────────────────────────────────────────────────────────
from engine.database import init_db
init_db()

# ── Import data & AI engines ─────────────────────────────────────────────────
from engine.data_fetcher import fetch_macro_data, fetch_fear_greed_inputs
from engine.ai_engine import get_top_alert, detect_regime

# ── Import modules ───────────────────────────────────────────────────────────
from modules import (
    portfolio,
    risk,
    fear_greed,
    macro,
    calendar_module,
    news,
    trade_ideas,
    sector_flows,
    watchlist,
    alpha_lab,
    query,
)


def _api_status() -> tuple[bool, bool]:
    """Return (has_anthropic, has_fred)"""
    ak = os.getenv("ANTHROPIC_API_KEY", "")
    fk = os.getenv("FRED_API_KEY", "")
    return bool(ak and not ak.startswith("your_")), bool(fk and not fk.startswith("your_"))


def render_header():
    """Fixed-style top header with branding."""
    has_ai, has_fred = _api_status()
    ai_badge = "🟢 AI LIVE" if has_ai else "🔴 AI OFFLINE"
    fred_badge = "🟢 FRED LIVE" if has_fred else "🔴 FRED OFFLINE"

    st.markdown(
        f"""<div style='background:#0a0a0f;border-bottom:1px solid #1e1e2e;
        padding:8px 0 12px;margin-bottom:0;'>
        <div style='display:flex;justify-content:space-between;align-items:center;'>
          <div>
            <span style='color:#00d4aa;font-family:monospace;font-size:20px;font-weight:bold;
              letter-spacing:3px;'>ALPHA TERMINAL</span>
            <span style='color:#555570;font-family:monospace;font-size:14px;margin-left:8px;'>v2</span>
          </div>
          <div style='display:flex;gap:16px;align-items:center;'>
            <span style='color:#555570;font-size:12px;'>{ai_badge}</span>
            <span style='color:#555570;font-size:12px;'>{fred_badge}</span>
            <span style='color:#555570;font-size:11px;font-family:monospace;'>
              AI-Powered Quant Research & Trading</span>
          </div>
        </div>
        </div>""",
        unsafe_allow_html=True,
    )


_TICKER_BETAS = {
    "AAPL": 1.2, "AMZN": 1.3, "BRK-B": 0.8, "MSFT": 1.1,
    "NVDA": 1.8, "O": 0.5, "SPAXX": 0.0, "TSLA": 2.0,
    "UNH": 0.7, "VTI": 1.0,
}
_TICKER_QQQ_CORR = {
    "AAPL": 0.87, "AMZN": 0.80, "BRK-B": 0.55, "MSFT": 0.88,
    "NVDA": 0.82, "O": 0.35, "SPAXX": 0.0, "TSLA": 0.72,
    "UNH": 0.45, "VTI": 0.91,
}
_O_ANNUAL_DIV = 3.08  # Realty Income approximate annual dividend per share


def render_alert_banner():
    """Module 1: Alert Banner — dynamic accumulation zone, earnings, and risk checks."""
    import datetime as _dt

    try:
        macro_data = fetch_macro_data()
        fg_data = fetch_fear_greed_inputs()
        vix = macro_data.get("VIX", 18)
        fg_score = fg_data.get("composite", 50)
        spread = macro_data.get("spread_10_2", 0)
    except Exception:
        vix, fg_score, spread = 18.0, 50.0, 0.0

    alert_level = "ALL_CLEAR"
    alert_messages: list = []

    try:
        from engine import database as db
        from engine.data_fetcher import fetch_portfolio_data, fetch_earnings_calendar

        positions = db.get_positions()
        if not positions.empty:
            portfolio_df = fetch_portfolio_data(positions)

            # ── Check 1: Accumulation zones ──────────────────────────────
            for _, row in portfolio_df.iterrows():
                t = row["ticker"]
                price = float(row.get("current_price", 0) or 0)
                cost = float(row.get("avg_cost", price) or price)
                in_zone, zone_label = False, ""

                if t == "MSFT" and price > 0 and price < 360:
                    in_zone, zone_label = True, f"MSFT ${price:.0f} < $360 accumulation zone"
                elif t == "NVDA" and cost > 0 and price < cost * 1.05:
                    in_zone, zone_label = True, f"NVDA ${price:.0f} near cost basis (fwd P/E proxy)"
                elif t == "O" and price > 0 and (_O_ANNUAL_DIV / price * 100) > 5.5:
                    yield_pct = _O_ANNUAL_DIV / price * 100
                    in_zone, zone_label = True, f"O yield {yield_pct:.2f}% > 5.5% accumulation"
                elif t == "AAPL" and price > 0 and price < 180:
                    in_zone, zone_label = True, f"AAPL ${price:.0f} < 25x fwd EPS ($180)"

                if in_zone:
                    alert_level = "CRITICAL"
                    alert_messages.append(zone_label)

            # ── Check 2: Earnings within 5 days ──────────────────────────
            held = set(portfolio_df["ticker"].str.upper())
            today = _dt.date.today()
            for e in fetch_earnings_calendar():
                try:
                    e_date = e["date"] if isinstance(e["date"], _dt.date) else _dt.date.fromisoformat(e["date"])
                    days_away = (e_date - today).days
                    # Strictly future (days_away >= 1) and within 5-day window
                    if 1 <= days_away <= 5 and e["ticker"] in held:
                        if alert_level != "CRITICAL":
                            alert_level = "CAUTION"
                        alert_messages.append(f"{e['ticker']} earnings in {days_away}d ⚡")
                except Exception:
                    pass

            # ── Check 3: QQQ correlation > 0.85 or portfolio beta > 1.3 ──
            total_mv = portfolio_df["market_value"].sum()
            if total_mv > 0:
                w_map = (portfolio_df.set_index("ticker")["market_value"] / total_mv).to_dict()
                wt_beta = sum(_TICKER_BETAS.get(t, 1.0) * w for t, w in w_map.items())
                wt_qqq = sum(_TICKER_QQQ_CORR.get(t, 0.70) * w for t, w in w_map.items())

                if wt_qqq > 0.85 or wt_beta > 1.3:
                    if alert_level != "CRITICAL":
                        alert_level = "CAUTION"
                    if wt_qqq > 0.85:
                        alert_messages.append(f"QQQ corr ~{wt_qqq:.2f} > 0.85 ⚠️")
                    if wt_beta > 1.3:
                        alert_messages.append(f"Portfolio beta ~{wt_beta:.2f} > 1.3 ⚠️")

    except Exception:
        pass

    # ── Compose final alert ───────────────────────────────────────────────
    if alert_level == "CRITICAL":
        color, emoji, prefix = "#ff4757", "🔴", "ACCUMULATION ALERT"
    elif alert_level == "CAUTION":
        color, emoji, prefix = "#ffa502", "⚡", "CAUTION"
    else:
        color, emoji, prefix = "#00d4aa", "✅", "ALL CLEAR"

    if alert_messages:
        msg_str = " | ".join(alert_messages[:4])
        alert_text = f"{emoji} {prefix} — {msg_str}"
    else:
        # Fallback: regime-based alert from ai_engine
        fallback = get_top_alert(vix, fg_score, spread)
        alert_text = fallback["text"]
        color = fallback["color"]

    st.markdown(
        f"""<div style='background:#0a0a0f;border:1px solid {color};border-radius:6px;
        padding:10px 16px;margin:8px 0 16px;text-align:center;'>
        <span style='color:{color};font-family:monospace;font-size:13px;font-weight:bold;'>
          {alert_text}
        </span>
        </div>""",
        unsafe_allow_html=True,
    )
    regime_info = detect_regime(vix, spread, fg_score)
    return regime_info.get("regime", "NEUTRAL"), fg_score


def main():
    render_header()

    # Global state
    try:
        macro_data = fetch_macro_data()
        fg_data = fetch_fear_greed_inputs()
        fg_score = fg_data.get("composite", 50.0)
        vix = macro_data.get("VIX", 18.0)
        spread = macro_data.get("spread_10_2", 0.0)
        regime_info = detect_regime(vix, spread, fg_score)
        regime = regime_info["regime"]
    except Exception:
        fg_score = 50.0
        regime = "NEUTRAL"

    # Alert banner (Module 1)
    regime, fg_score = render_alert_banner()

    # ── Navigation sidebar ───────────────────────────────────────────────
    with st.sidebar:
        st.markdown(
            """<div style='color:#00d4aa;font-family:monospace;font-weight:bold;
            font-size:16px;margin-bottom:16px;'>ALPHA TERMINAL v2</div>""",
            unsafe_allow_html=True,
        )
        nav = st.radio(
            "Navigate",
            [
                "🏠 Dashboard",
                "💼 Portfolio",
                "🛡️ Risk Analytics",
                "😨 Fear & Greed",
                "🌐 Macro",
                "📅 Calendar",
                "📰 News Analyst",
                "💡 Trade Ideas",
                "🔄 Sector Flows",
                "👁️ Watchlist",
                "🧪 Alpha Lab",
                "🔍 Query",
            ],
            label_visibility="collapsed",
        )

        st.markdown("---")
        has_ai, has_fred = _api_status()
        st.markdown(
            f"""<div style='font-size:11px;color:#555570;'>
            <div>ANTHROPIC: {'✅' if has_ai else '❌ Set key in .env'}</div>
            <div style='margin-top:4px;'>FRED: {'✅' if has_fred else '❌ Set key in .env'}</div>
            </div>""",
            unsafe_allow_html=True,
        )

        # ── Budget status ──────────────────────────────────────────────────
        try:
            from engine.ai_engine import budget_governor
            if budget_governor is not None:
                bsum = budget_governor.get_mtd_summary()
                tier = bsum["tier"]
                tier_badge = {"GREEN": "🟢", "YELLOW": "🟡", "ORANGE": "🟠", "RED": "🔴"}.get(tier, "⚪")
                tier_color = {"GREEN": "#00d4aa", "YELLOW": "#ffa502", "ORANGE": "#ff6b35", "RED": "#ff4757"}.get(tier, "#555570")
                st.markdown(
                    f"""<div style='margin-top:12px;padding:8px;background:#12121a;
                    border:1px solid {tier_color};border-radius:6px;font-size:11px;font-family:monospace;'>
                    <div style='color:{tier_color};font-weight:bold;'>
                      {tier_badge} AI BUDGET {tier}</div>
                    <div style='color:#555570;margin-top:4px;'>
                      MTD: ${bsum['spend']:.2f} / ${bsum['ceiling']:.0f}
                      ({bsum['pct_used']:.0f}%)</div>
                    <div style='color:#555570;'>
                      Proj: ${bsum['projection']:.2f} | Left: ${bsum['remaining']:.2f}</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
        except Exception:
            pass

    # ── Budget tier banners ───────────────────────────────────────────────
    try:
        from engine.ai_engine import budget_governor as _bg
        if _bg is not None:
            _bsum = _bg.get_mtd_summary()
            _tier = _bsum["tier"]
            if _tier == "RED":
                st.error("⛔ BUDGET CEILING REACHED — only manual queries allowed")
            elif _tier == "ORANGE":
                st.warning("🟠 BUDGET DEFENSIVE MODE — some features paused to reduce costs")
    except Exception:
        pass

    # ── Dashboard (overview) ──────────────────────────────────────────────
    if nav == "🏠 Dashboard":
        st.markdown("## Overview")

        col1, col2 = st.columns(2)
        with col1:
            portfolio.render(regime=regime)
        with col2:
            fear_greed.render()

        st.markdown("---")

        col3, col4 = st.columns(2)
        with col3:
            macro.render()
        with col4:
            news.render()

        st.markdown("---")

        col5, col6 = st.columns(2)
        with col5:
            trade_ideas.render(fg_score=fg_score)
        with col6:
            sector_flows.render()

    elif nav == "💼 Portfolio":
        portfolio.render(regime=regime)
        st.markdown("---")
        risk.render()

    elif nav == "🛡️ Risk Analytics":
        risk.render()

    elif nav == "😨 Fear & Greed":
        fear_greed.render()

    elif nav == "🌐 Macro":
        macro.render()

    elif nav == "📅 Calendar":
        calendar_module.render()

    elif nav == "📰 News Analyst":
        news.render()

    elif nav == "💡 Trade Ideas":
        trade_ideas.render(fg_score=fg_score)

    elif nav == "🔄 Sector Flows":
        sector_flows.render()

    elif nav == "👁️ Watchlist":
        watchlist.render()

    elif nav == "🧪 Alpha Lab":
        alpha_lab.render()

    elif nav == "🔍 Query":
        query.render(fg_score=fg_score)

    # ── Footer ────────────────────────────────────────────────────────────
    st.markdown(
        """<div style='border-top:1px solid #1e1e2e;margin-top:3rem;padding-top:1rem;
        text-align:center;'>
        <span style='color:#555570;font-size:11px;font-family:monospace;'>
        ALPHA TERMINAL v2 · Not financial advice · All signals require independent validation ·
        🟢 HIGH: Live data · 🟡 MEDIUM: Inferred · 🔴 UNVALIDATED: Hypothesis · ✅ VALIDATED: p < 0.05
        </span>
        </div>""",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
