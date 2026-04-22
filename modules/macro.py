"""Module 5: Macro Dashboard"""
import re
import streamlit as st
import plotly.graph_objects as go
import pandas as pd
from engine.data_fetcher import fetch_macro_data, fetch_history
from engine.ai_engine import analyze_macro




def _md_to_html(text: str) -> str:
    """Convert common markdown patterns to HTML for embedding in styled divs."""
    # Headers → bold lines
    text = re.sub(r'^#{1,3} (.+)$', r'<strong>\1</strong>', text, flags=re.MULTILINE)
    # Bold
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    # Italic
    text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
    # Horizontal rules
    text = re.sub(r'^---+$', '<hr style="border-color:#1e1e2e;margin:6px 0;">', text, flags=re.MULTILINE)
    # Newlines to <br>
    text = text.replace('\n', '<br>')
    return text


def _color(val, good_positive=True):
    if val > 0:
        return "#00d4aa" if good_positive else "#ff4757"
    elif val < 0:
        return "#ff4757" if good_positive else "#00d4aa"
    return "#e8e8e8"


def _macro_card(label: str, value: str, change: str = "", chg_color: str = "#e8e8e8", note: str = ""):
    st.markdown(
        f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
        padding:14px 16px;height:100%;'>
        <div style='color:#555570;font-size:11px;letter-spacing:1px;'>{label}</div>
        <div style='color:#e8e8e8;font-family:monospace;font-size:22px;font-weight:bold;margin:4px 0;'>{value}</div>
        <div style='color:{chg_color};font-size:13px;'>{change}</div>
        <div style='color:#555570;font-size:11px;margin-top:4px;'>{note}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def render():
    st.markdown("### 🌐 Macro Dashboard")

    macro = fetch_macro_data()
    vix = macro.get("VIX", 18.5)
    vix_chg = macro.get("VIX_chg", 0)
    y2 = macro.get("yield_2y", 4.8)
    y10 = macro.get("yield_10y", 4.5)
    spread = macro.get("spread_10_2", -0.3)
    dxy = macro.get("DXY", 104.2)
    dxy_chg = macro.get("DXY_chg", 0)
    hyg = macro.get("HYG", 76.0)
    hyg_chg = macro.get("HYG_chg", 0)
    gld = macro.get("GLD", 225.0)
    gld_chg = macro.get("GLD_chg", 0)
    fed = macro.get("fed_funds", 5.25)

    # Row 1: VIX, Fed Funds, DXY
    cols = st.columns(3)
    with cols[0]:
        vix_color = "#ff4757" if vix > 25 else ("#ffa502" if vix > 18 else "#00d4aa")
        chg_col = "#ff4757" if vix_chg > 0 else "#00d4aa"
        _macro_card(
            "VIX (CBOE Vol Index)", f"{vix:.1f}",
            f"{vix_chg:+.2f} today", chg_col,
            "🔴 > 25 | 🟡 18-25 | 🟢 < 18",
        )
    with cols[1]:
        _macro_card(
            "FED FUNDS RATE", f"{fed:.2f}%",
            "Target range", "#e8e8e8",
            "🟢 HIGH — FRED DFF series",
        )
    with cols[2]:
        dxy_col = _color(dxy_chg, good_positive=False)
        _macro_card(
            "DXY (US Dollar Index)", f"{dxy:.1f}",
            f"{dxy_chg:+.2f} today", dxy_col,
            ">105 = strong dollar headwind",
        )

    st.markdown("")

    # Row 2: 2Y, 10Y, Spread
    cols2 = st.columns(3)
    with cols2[0]:
        _macro_card(
            "2Y TREASURY YIELD", f"{y2:.3f}%",
            "Fed expectations proxy", "#e8e8e8",
            "🟢 HIGH — FRED DGS2" if macro.get("fed_funds") else "🟡 MEDIUM — placeholder",
        )
    with cols2[1]:
        _macro_card(
            "10Y TREASURY YIELD", f"{y10:.3f}%",
            "Long-term growth/inflation", "#e8e8e8",
            "🟢 HIGH — FRED DGS10" if macro.get("fed_funds") else "🟡 MEDIUM — placeholder",
        )
    with cols2[2]:
        spread_col = "#ff4757" if spread < -0.5 else ("#ffa502" if spread < 0 else "#00d4aa")
        inv = "INVERTED ⚠️" if spread < 0 else "NORMAL"
        _macro_card(
            "10Y-2Y SPREAD", f"{spread:+.3f}%",
            inv, spread_col,
            "< 0 = inversion (recession signal) 🟡 MEDIUM",
        )

    st.markdown("")

    # Row 3: HYG, GLD, SPY
    cols3 = st.columns(3)
    with cols3[0]:
        hyg_col = "#ff4757" if hyg_chg < -0.3 else ("#ffa502" if hyg_chg < 0 else "#00d4aa")
        _macro_card(
            "HYG (High Yield ETF)", f"${hyg:.2f}",
            f"{hyg_chg:+.2f} today", hyg_col,
            "Credit stress barometer 🟢 HIGH",
        )
    with cols3[1]:
        gld_col = _color(gld_chg, good_positive=True)
        _macro_card(
            "GLD (Gold ETF)", f"${gld:.2f}",
            f"{gld_chg:+.2f} today", gld_col,
            "Inflation/geo hedge 🟢 HIGH",
        )
    with cols3[2]:
        spy = macro.get("SPY", 518)
        _macro_card(
            "SPY (S&P 500 ETF)", f"${spy:.2f}",
            "Equity benchmark", "#e8e8e8",
            "🟢 HIGH — yfinance",
        )

    # ── Additional Indicators: Copper/Gold + EFA/SPY + HYG SMA ──────────
    st.markdown("")
    copper_gold = macro.get("copper_gold_ratio", 0.109)
    efa_spy = macro.get("efa_spy_ratio", 0.139)

    cols_add = st.columns(3)
    with cols_add[0]:
        # Copper/Gold ratio — rising = risk-on signal
        cg_note = "Rising = risk-on / reflationary signal"
        cg_color = "#00d4aa" if copper_gold > 0.110 else ("#ffa502" if copper_gold > 0.100 else "#ff4757")
        _macro_card(
            "COPPER/GOLD RATIO (CPER/GLD)",
            f"{copper_gold:.4f}",
            "> 0.110 = reflationary", cg_color,
            f"🟡 MEDIUM — {cg_note}",
        )
    with cols_add[1]:
        # EFA/SPY ratio — rising = international outperforming domestic
        es_chg_str = "Intl outperforming" if efa_spy > 0.140 else "Domestic leading"
        es_color = "#00d4aa" if efa_spy > 0.140 else "#ffa502"
        _macro_card(
            "EFA/SPY RATIO (Intl vs Domestic)",
            f"{efa_spy:.4f}",
            es_chg_str, es_color,
            "🟡 MEDIUM — rising = intl rotation signal",
        )
    with cols_add[2]:
        # HYG SMA context card
        hyg_sma_val = None
        try:
            _hyg_h = fetch_history("HYG", period="6mo")
            if _hyg_h is not None and not _hyg_h.empty and len(_hyg_h) >= 20:
                _close = _hyg_h["Close"]
                if isinstance(_close, pd.DataFrame):
                    _close = _close.squeeze()
                hyg_sma_val = float(_close.rolling(20).mean().iloc[-1])
        except Exception:
            pass
        sma_str = f"${hyg_sma_val:.2f}" if hyg_sma_val else "N/A"
        sma_note = (
            ("Above SMA — credit stable" if hyg >= hyg_sma_val else "Below SMA — credit stress ⚠️")
            if hyg_sma_val else "Computing..."
        )
        sma_color = "#00d4aa" if (hyg_sma_val and hyg >= hyg_sma_val) else "#ffa502"
        _macro_card(
            "HYG 20-DAY SMA",
            sma_str,
            sma_note, sma_color,
            "🟢 HIGH — yfinance 6-month history",
        )

    # HYG price vs 20-day SMA mini chart
    with st.expander("📊 HYG Credit Trend — Price vs 20-Day SMA"):
        try:
            hyg_hist = fetch_history("HYG", period="6mo")
            if hyg_hist is not None and not hyg_hist.empty:
                hyg_close = hyg_hist["Close"]
                if isinstance(hyg_close, pd.DataFrame):
                    hyg_close = hyg_close.squeeze()
                hyg_sma20 = hyg_close.rolling(20).mean()
                fig_hyg = go.Figure()
                fig_hyg.add_trace(go.Scatter(
                    x=hyg_hist.index, y=hyg_close,
                    name="HYG Price", line=dict(color="#00d4aa", width=1.5),
                ))
                fig_hyg.add_trace(go.Scatter(
                    x=hyg_hist.index, y=hyg_sma20,
                    name="20D SMA", line=dict(color="#ffa502", width=1.5, dash="dash"),
                ))
                fig_hyg.update_layout(
                    paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
                    font=dict(color="#e8e8e8"), height=200,
                    margin=dict(t=10, b=20, l=40, r=10),
                    legend=dict(orientation="h", y=1.1),
                    xaxis=dict(gridcolor="#1e1e2e"),
                    yaxis=dict(gridcolor="#1e1e2e", title="HYG $"),
                )
                st.plotly_chart(fig_hyg, use_container_width=True)
                st.caption("🟢 HIGH — HYG price vs 20-day SMA (yfinance)")
        except Exception as _e:
            st.caption(f"Chart unavailable: {_e}")

    # Yield curve visualization
    st.markdown("---")
    st.markdown("#### Yield Curve")
    maturities = ["Fed Funds", "2Y", "10Y"]
    yields_vals = [fed, y2, y10]
    fig_yc = go.Figure(go.Scatter(
        x=maturities, y=yields_vals,
        mode="lines+markers+text",
        text=[f"{v:.2f}%" for v in yields_vals],
        textposition="top center",
        line=dict(color="#00d4aa", width=2),
        marker=dict(size=8, color="#00d4aa"),
    ))
    fig_yc.update_layout(
        paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
        font=dict(color="#e8e8e8"),
        yaxis_title="Yield %", height=220,
        margin=dict(t=20, b=20, l=40, r=20),
        yaxis=dict(
            range=[min(yields_vals) - 0.4, max(yields_vals) + 0.4],
            gridcolor="#1e1e2e",
        ),
        xaxis=dict(gridcolor="#1e1e2e"),
    )
    st.plotly_chart(fig_yc, use_container_width=True)

    # AI interpretation
    st.markdown("---")
    with st.spinner("AI analyzing macro..."):
        interpretation = analyze_macro(macro)
    st.markdown(
        f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;padding:16px;'>
        <span style='color:#555570;font-size:11px;'>AI MACRO INTERPRETATION</span><br><br>
        <span style='color:#e8e8e8;'>{_md_to_html(interpretation)}</span>
        </div>""",
        unsafe_allow_html=True,
    )

    # 10Y history sparkline
    with st.expander("📊 10Y Yield History"):
        spy_hist = fetch_history("SPY", period="6mo")
        if spy_hist is not None and not spy_hist.empty:
            fig2 = go.Figure(go.Scatter(
                x=spy_hist.index,
                y=spy_hist["Close"],
                fill="tozeroy",
                line=dict(color="#00d4aa", width=1.5),
                fillcolor="rgba(0,212,170,0.08)",
            ))
            fig2.update_layout(
                paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
                font=dict(color="#e8e8e8"),
                height=200, margin=dict(t=10, b=10, l=40, r=10),
                yaxis_title="SPY $",
                xaxis=dict(gridcolor="#1e1e2e"),
                yaxis=dict(gridcolor="#1e1e2e"),
            )
            st.plotly_chart(fig2, use_container_width=True)
            st.caption("SPY 6-month price history 🟢 HIGH — yfinance")
