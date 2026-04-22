"""Module 4: Alpha Fear & Greed Composite"""
import streamlit as st
import plotly.graph_objects as go
from engine.data_fetcher import fetch_fear_greed_inputs
from engine.ai_engine import analyze_fear_greed


def _gauge_color(score: float) -> str:
    if score >= 75:
        return "#ff4757"
    elif score >= 55:
        return "#ffa502"
    elif score >= 45:
        return "#e8e8e8"
    elif score >= 25:
        return "#70a1ff"
    else:
        return "#5352ed"


def _label(score: float) -> str:
    if score >= 75:
        return "EXTREME GREED"
    elif score >= 55:
        return "GREED"
    elif score >= 45:
        return "NEUTRAL"
    elif score >= 25:
        return "FEAR"
    else:
        return "EXTREME FEAR"


def render():
    st.markdown("### 😨 Alpha Fear & Greed Composite")

    fg = fetch_fear_greed_inputs()
    score = fg["composite"]
    color = _gauge_color(score)
    label = _label(score)

    col1, col2 = st.columns([1, 1])

    with col1:
        # Gauge chart
        fig = go.Figure(go.Indicator(
            mode="gauge+number",
            value=score,
            domain={"x": [0, 1], "y": [0, 1]},
            title={"text": f"<b>{label}</b>", "font": {"color": color, "size": 16}},
            gauge={
                "axis": {"range": [0, 100], "tickcolor": "#555570",
                         "tickfont": {"color": "#555570"}},
                "bar": {"color": color, "thickness": 0.3},
                "bgcolor": "#12121a",
                "bordercolor": "#1e1e2e",
                "steps": [
                    {"range": [0, 25],  "color": "#1a0a1a"},
                    {"range": [25, 45], "color": "#0a1020"},
                    {"range": [45, 55], "color": "#0a0a0f"},
                    {"range": [55, 75], "color": "#1a1500"},
                    {"range": [75, 100],"color": "#1a0a0a"},
                ],
                "threshold": {
                    "line": {"color": "#e8e8e8", "width": 2},
                    "thickness": 0.75,
                    "value": score,
                },
            },
            number={"font": {"color": color, "size": 48}, "suffix": "/100"},
        ))
        fig.update_layout(
            paper_bgcolor="#12121a",
            font=dict(color="#e8e8e8"),
            height=320,
            margin=dict(t=30, b=10, l=10, r=10),
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("#### Component Breakdown")
        components = [
            ("Volatility (VIX)",     fg["volatility"],   "25%", f"VIX: {fg['vix']:.1f}"),
            ("Credit/Rates",          fg["credit_rates"], "30%", f"10-2: {fg['spread_10_2']:+.2f}%"),
            ("Market Breadth",        fg["breadth"],      "25%", "Adv/Dec proxy"),
            ("Cross-Asset",           fg["cross_asset"],  "20%", "GLD vs SPY"),
        ]
        for name, val, weight, detail in components:
            bar_color = _gauge_color(val)
            pct = val / 100
            st.markdown(
                f"""<div style='background:#12121a;border:1px solid #1e1e2e;
                border-radius:6px;padding:8px 12px;margin-bottom:8px;'>
                <div style='display:flex;justify-content:space-between;margin-bottom:4px;'>
                  <span style='color:#e8e8e8;font-size:13px;'>{name}</span>
                  <span style='color:{bar_color};font-family:monospace;font-weight:bold;'>{val:.0f}</span>
                </div>
                <div style='background:#0a0a0f;border-radius:4px;height:8px;'>
                  <div style='background:{bar_color};width:{val}%;height:8px;border-radius:4px;'></div>
                </div>
                <div style='display:flex;justify-content:space-between;margin-top:3px;'>
                  <span style='color:#555570;font-size:11px;'>Weight: {weight}</span>
                  <span style='color:#555570;font-size:11px;'>{detail}</span>
                </div></div>""",
                unsafe_allow_html=True,
            )

    # AI interpretation
    st.markdown("---")
    interpretation = analyze_fear_greed(fg)
    st.markdown(
        f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;padding:16px;'>
        <span style='color:#555570;font-size:11px;'>AI INTERPRETATION</span><br>
        <span style='color:#e8e8e8;'>{interpretation}</span>
        </div>""",
        unsafe_allow_html=True,
    )

    # Historical context callout
    st.markdown(
        """<div style='margin-top:12px;padding:10px 14px;background:#0a0a0f;
        border-left:3px solid #ffa502;border-radius:4px;'>
        <span style='color:#ffa502;font-size:11px;font-weight:bold;'>METHODOLOGY</span><br>
        <span style='color:#555570;font-size:12px;'>
        Composite = Volatility×25% + Credit/Rates×30% + Breadth×25% + Cross-Asset×20%.
        All components normalized 0-100 (0=extreme fear, 100=extreme greed).
        🟡 MEDIUM confidence — inferred from verified market data.</span>
        </div>""",
        unsafe_allow_html=True,
    )
