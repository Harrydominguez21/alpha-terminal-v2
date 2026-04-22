"""Module 8: Trade Idea Engine"""
import html as _html
import streamlit as st
import pandas as pd
from engine.data_fetcher import fetch_macro_data, fetch_portfolio_data, fetch_earnings_calendar
from engine.ai_engine import generate_trade_ideas, detect_regime, get_client
from engine import database as db


def _confidence_color(conf: str) -> str:
    if "HIGH" in conf or "🟢" in conf:
        return "#00d4aa"
    elif "MEDIUM" in conf or "🟡" in conf:
        return "#ffa502"
    return "#ff4757"


def _direction_color(direction: str) -> str:
    return "#00d4aa" if direction.upper() == "LONG" else "#ff4757"


def render(fg_score: float = 50.0):
    st.markdown("### 💡 Trade Idea Engine")

    macro = fetch_macro_data()
    vix = macro.get("VIX", 18)
    regime_info = detect_regime(vix, macro.get("spread_10_2", 0), fg_score)
    regime = regime_info["regime"]

    positions = db.get_positions()
    portfolio_df = fetch_portfolio_data(positions) if not positions.empty else None

    # Regime context bar
    st.markdown(
        f"""<div style='background:#12121a;border:1px solid {regime_info["color"]};
        border-radius:6px;padding:10px 16px;margin-bottom:16px;'>
        <span style='color:#555570;font-size:11px;'>CURRENT REGIME</span>&nbsp;&nbsp;
        <span style='color:{regime_info["color"]};font-weight:bold;font-family:monospace;'>{regime}</span>
        &nbsp;&nbsp;<span style='color:#555570;font-size:12px;'>{regime_info["description"]}</span>
        </div>""",
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([3, 1])
    with col2:
        if st.button("🔄 Generate New Ideas", use_container_width=True):
            st.cache_data.clear() if hasattr(st, "cache_data") else None
            st.rerun()

    with st.spinner("AI generating trade ideas..."):
        ideas = generate_trade_ideas(portfolio_df, macro, fg_score)

    if not ideas:
        st.info("No ideas available. Configure ANTHROPIC_API_KEY for AI-powered trade ideas.")
        return

    # Check earnings calendar for calendar conflicts
    earnings = {e["ticker"]: e["date"] for e in fetch_earnings_calendar()}

    for i, idea in enumerate(ideas):
        ticker = idea.get("ticker", "?")
        direction = idea.get("direction", "LONG").upper()
        conf_str = idea.get("confidence", "🟡 MEDIUM")
        entry = idea.get("entry", 0)
        target = idea.get("target", 0)
        stop = idea.get("stop", 0)
        rr = abs(target - entry) / abs(entry - stop) if abs(entry - stop) > 0 else 0
        conf_color = _confidence_color(conf_str)
        dir_color = _direction_color(direction)

        # Earnings conflict warning
        calendar_note = ""
        if ticker in earnings:
            calendar_note = f"⚠️ Earnings: {earnings[ticker]} — consider sizing down pre-event"

        # Escape all user/AI-supplied text before injecting into HTML to prevent
        # raw tags (e.g. "<22x" in reasoning) from breaking the DOM structure.
        reasoning_safe = _html.escape(idea.get("reasoning", ""))
        sizing_safe    = _html.escape(idea.get("sizing", "—"))
        risk_safe      = _html.escape(idea.get("risk", "—"))
        timeframe_safe = _html.escape(idea.get("timeframe", "—"))
        cal_safe       = _html.escape(calendar_note)

        calendar_html = (
            f'<div style="color:#ffa502;font-size:12px;margin-top:8px;">{cal_safe}</div>'
            if cal_safe else ""
        )

        st.markdown(
            f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
            padding:16px;margin-bottom:16px;'>
            <div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;'>
              <div>
                <span style='color:{dir_color};font-family:monospace;font-size:20px;font-weight:bold;'>
                  {ticker}</span>
                <span style='background:{dir_color};color:#0a0a0f;padding:3px 10px;border-radius:4px;
                  font-size:12px;font-weight:bold;margin-left:10px;'>{direction}</span>
                <span style='background:#1e1e2e;color:{conf_color};padding:3px 10px;border-radius:4px;
                  font-size:12px;margin-left:6px;'>{conf_str}</span>
                <span style='color:#555570;font-size:12px;margin-left:10px;'>
                  {idea.get("type","equity").upper()} · {timeframe_safe}</span>
              </div>
              <div style='text-align:right;'>
                <span style='color:#555570;font-size:11px;'>R:R</span>
                <span style='color:#e8e8e8;font-family:monospace;font-size:16px;margin-left:6px;'>
                  {rr:.1f}x</span>
              </div>
            </div>
            <div style='display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:12px;'>
              <div style='background:#0a0a0f;border-radius:6px;padding:10px;text-align:center;'>
                <div style='color:#555570;font-size:11px;'>ENTRY</div>
                <div style='color:#e8e8e8;font-family:monospace;font-size:16px;font-weight:bold;'>
                  ${entry:.2f}</div>
              </div>
              <div style='background:#0a0a0f;border-radius:6px;padding:10px;text-align:center;'>
                <div style='color:#555570;font-size:11px;'>TARGET</div>
                <div style='color:#00d4aa;font-family:monospace;font-size:16px;font-weight:bold;'>
                  ${target:.2f}</div>
              </div>
              <div style='background:#0a0a0f;border-radius:6px;padding:10px;text-align:center;'>
                <div style='color:#555570;font-size:11px;'>STOP</div>
                <div style='color:#ff4757;font-family:monospace;font-size:16px;font-weight:bold;'>
                  ${stop:.2f}</div>
              </div>
            </div>
            <div style='color:#e8e8e8;font-size:13px;line-height:1.6;margin-bottom:10px;'>
              {reasoning_safe}</div>
            <div style='display:flex;justify-content:space-between;align-items:center;
              border-top:1px solid #1e1e2e;padding-top:10px;'>
              <div>
                <span style='color:#555570;font-size:11px;'>SIZING: </span>
                <span style='color:#ffa502;font-size:12px;'>{sizing_safe}</span>
              </div>
              <div>
                <span style='color:#555570;font-size:11px;'>RISK: </span>
                <span style='color:#ff4757;font-size:12px;'>{risk_safe}</span>
              </div>
            </div>
            {calendar_html}</div>""",
            unsafe_allow_html=True,
        )

        # Log to journal button
        col_a, col_b, _ = st.columns([1, 1, 3])
        with col_a:
            if st.button(f"📝 Log to Journal", key=f"log_{i}_{ticker}"):
                db.add_trade(
                    ticker=ticker,
                    direction=direction,
                    entry=entry,
                    target=target,
                    stop=stop,
                    reasoning=idea.get("reasoning", ""),
                    regime=regime,
                    confidence=conf_str.replace("🟢 ", "").replace("🟡 ", "").replace("🔴 ", ""),
                    source="ai_engine",
                )
                st.success(f"✅ {ticker} logged to trade journal")
        with col_b:
            if st.button(f"🔬 Create Hypothesis", key=f"hyp_{i}_{ticker}"):
                db.add_hypothesis(
                    hypothesis_text=f"{ticker} {direction} — {idea.get('reasoning','')[:100]}",
                    original_trade_idea=f"{direction} {ticker} @ ${entry}",
                    original_reasoning=idea.get("reasoning", ""),
                    test_description=f"Track {ticker} {direction} from ${entry} to ${target} with stop ${stop}",
                    priority=2 if "MEDIUM" in conf_str else 3,
                )
                st.success(f"✅ Hypothesis created in Alpha Lab")

    # Sizing rules reminder
    st.markdown(
        """<div style='background:#0a0a0f;border:1px solid #1e1e2e;border-radius:6px;padding:12px 16px;'>
        <span style='color:#555570;font-size:11px;font-weight:bold;'>POSITION SIZING RULES</span><br>
        <span style='color:#555570;font-size:12px;'>
        Max single-name: 20% · Options risk: 2% max · Futures: 1% max<br>
        🟢 HIGH = full size · 🟡 MEDIUM = 2/3 size · 🔴 UNVALIDATED = 1/3 size
        </span>
        </div>""",
        unsafe_allow_html=True,
    )
