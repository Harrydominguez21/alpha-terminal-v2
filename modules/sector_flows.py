"""Module 9: Sector Flows & Rotation"""
import re
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from engine.data_fetcher import fetch_sector_data
from engine.ai_engine import analyze_sector_rotation


def _md_to_html(text: str) -> str:
    """Convert common markdown patterns to HTML for embedding in styled divs."""
    text = re.sub(r'^#{1,3} (.+)$', r'<strong>\1</strong>', text, flags=re.MULTILINE)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
    text = re.sub(r'^---+$', '<hr style="border-color:#1e1e2e;margin:6px 0;">', text, flags=re.MULTILINE)
    text = text.replace('\n', '<br>')
    return text


def render():
    st.markdown("### 🔄 Sector Flows & Rotation")

    sector_df = fetch_sector_data()

    if sector_df.empty:
        st.info("Sector data unavailable.")
        return

    # Color coding helper
    def cell_color(val):
        if val > 2:   return "#00d4aa"
        elif val > 0:  return "#4ecdc4"
        elif val > -2: return "#ffa502"
        else:          return "#ff4757"

    # Main table
    st.markdown("#### Sector Performance Table")

    display_rows = []
    for _, row in sector_df.iterrows():
        display_rows.append({
            "ETF":      row["ticker"],
            "Sector":   row["sector"],
            "Price":    f"${row['price']:.2f}",
            "1D":       f"{row['chg_1d']:+.2f}%",
            "1W":       f"{row['chg_1w']:+.2f}%",
            "1M":       f"{row['chg_1m']:+.2f}%",
            "3M":       f"{row['chg_3m']:+.2f}%",
            "vs SPX":   f"{row['rel_spx']:+.2f}%",
        })

    df_disp = pd.DataFrame(display_rows)

    def style_sector(row):
        styles = [""] * len(row)
        col_map = {"1D": 3, "1W": 4, "1M": 5, "3M": 6, "vs SPX": 7}
        for col, idx in col_map.items():
            try:
                val = float(row[col].replace("%", "").replace("+", ""))
                styles[idx] = f"color: {cell_color(val)}"
            except Exception:
                pass
        return styles

    st.dataframe(
        df_disp.style.apply(style_sector, axis=1),
        hide_index=True,
        use_container_width=True,
    )
    st.caption("🟢 HIGH — yfinance prices · 🟡 MEDIUM — % changes may include placeholders")

    # Heatmap visualization
    st.markdown("---")
    st.markdown("#### Sector Heatmap (1-Month Performance)")

    colors = [cell_color(v) for v in sector_df["chg_1m"]]
    fig = go.Figure(go.Bar(
        x=sector_df["ticker"],
        y=sector_df["chg_1m"],
        marker_color=colors,
        text=[f"{v:+.1f}%" for v in sector_df["chg_1m"]],
        textposition="outside",
        textfont=dict(color="#e8e8e8", size=11),
    ))
    fig.add_hline(y=0, line_color="#555570", line_width=1)
    fig.update_layout(
        paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
        font=dict(color="#e8e8e8"),
        yaxis_title="1M Return %",
        height=320,
        margin=dict(t=20, b=20, l=40, r=20),
        yaxis=dict(gridcolor="#1e1e2e", zeroline=False),
        xaxis=dict(gridcolor="#1e1e2e"),
        bargap=0.2,
    )
    st.plotly_chart(fig, use_container_width=True)

    # Momentum ranking
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("#### 🚀 Leaders (1M)")
        leaders = sector_df.nlargest(4, "chg_1m")[["ticker", "sector", "chg_1m"]]
        for _, r in leaders.iterrows():
            st.markdown(
                f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:6px;
                padding:8px 14px;margin-bottom:6px;display:flex;justify-content:space-between;'>
                <span style='color:#e8e8e8;'><b>{r["ticker"]}</b> {r["sector"]}</span>
                <span style='color:#00d4aa;font-family:monospace;font-weight:bold;'>
                  {r["chg_1m"]:+.2f}%</span>
                </div>""",
                unsafe_allow_html=True,
            )

    with col2:
        st.markdown("#### 📉 Laggards (1M)")
        laggards = sector_df.nsmallest(4, "chg_1m")[["ticker", "sector", "chg_1m"]]
        for _, r in laggards.iterrows():
            st.markdown(
                f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:6px;
                padding:8px 14px;margin-bottom:6px;display:flex;justify-content:space-between;'>
                <span style='color:#e8e8e8;'><b>{r["ticker"]}</b> {r["sector"]}</span>
                <span style='color:#ff4757;font-family:monospace;font-weight:bold;'>
                  {r["chg_1m"]:+.2f}%</span>
                </div>""",
                unsafe_allow_html=True,
            )

    # AI rotation narrative
    st.markdown("---")
    with st.spinner("AI analyzing rotation..."):
        narrative = analyze_sector_rotation(sector_df)
    st.markdown(
        f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;padding:16px;'>
        <span style='color:#555570;font-size:11px;'>AI ROTATION NARRATIVE</span><br><br>
        <span style='color:#e8e8e8;'>{_md_to_html(narrative)}</span>
        </div>""",
        unsafe_allow_html=True,
    )

    # Rotation signals
    st.markdown("---")
    st.markdown("#### Rotation Signal Matrix")
    signals_data = []
    for _, row in sector_df.iterrows():
        momentum_1m = row["chg_1m"]
        momentum_3m = row["chg_3m"]
        signal = "STRONG BUY" if momentum_1m > 3 and momentum_3m > 8 else \
                 "BUY" if momentum_1m > 1 else \
                 "NEUTRAL" if momentum_1m > -1 else \
                 "REDUCE" if momentum_1m > -3 else "AVOID"
        signals_data.append({
            "Ticker": row["ticker"],
            "1M Mom": f"{row['chg_1m']:+.1f}%",
            "3M Mom": f"{row['chg_3m']:+.1f}%",
            "Signal": signal,
            "Confidence": "🟡 MEDIUM",
        })

    sig_df = pd.DataFrame(signals_data)
    st.dataframe(sig_df, hide_index=True, use_container_width=True)
    st.caption("🟡 MEDIUM — momentum-only signal; not validated with volume or flow data")
