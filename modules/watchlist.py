"""Module 10: Watchlist"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from engine.data_fetcher import fetch_watchlist_data, fetch_history
from engine.ai_engine import analyze_watchlist


def render():
    st.markdown("### 👁️ Watchlist")

    watchlist_df = fetch_watchlist_data()
    notes_dict = analyze_watchlist(watchlist_df)

    # Summary cards
    cols = st.columns(len(watchlist_df))
    for i, (_, row) in enumerate(watchlist_df.iterrows()):
        with cols[i]:
            chg_color = "#00d4aa" if row["chg_1d"] >= 0 else "#ff4757"
            vs_sma = ((row["price"] / row["sma200"]) - 1) * 100 if row["sma200"] else 0
            sma_color = "#00d4aa" if vs_sma >= 0 else "#ff4757"
            st.markdown(
                f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
                padding:10px;text-align:center;'>
                <div style='color:#00d4aa;font-family:monospace;font-weight:bold;font-size:14px;'>
                  {row["ticker"]}</div>
                <div style='color:#e8e8e8;font-family:monospace;font-size:18px;font-weight:bold;'>
                  ${row["price"]:.2f}</div>
                <div style='color:{chg_color};font-size:12px;'>{row["chg_1d"]:+.2f}%</div>
                <div style='color:{sma_color};font-size:10px;margin-top:4px;'>
                  vs 200SMA: {vs_sma:+.1f}%</div>
                </div>""",
                unsafe_allow_html=True,
            )

    st.markdown("---")

    # Detailed table
    st.markdown("#### Detail View")
    display_rows = []
    for _, row in watchlist_df.iterrows():
        vs_sma = ((row["price"] / row["sma200"]) - 1) * 100 if row["sma200"] else 0
        display_rows.append({
            "Ticker":   row["ticker"],
            "Name":     row["name"],
            "Price":    f"${row['price']:.2f}",
            "1D":       f"{row['chg_1d']:+.2f}%",
            "1W":       f"{row['chg_1w']:+.2f}%",
            "1M":       f"{row['chg_1m']:+.2f}%",
            "200SMA":   f"${row['sma200']:.2f}",
            "vs 200SMA":f"{vs_sma:+.1f}%",
        })

    df_disp = pd.DataFrame(display_rows)

    def style_wl(row):
        styles = [""] * len(row)
        for col, idx in [("1D", 3), ("1W", 4), ("1M", 5), ("vs 200SMA", 7)]:
            try:
                val = float(row[col].replace("%", "").replace("+", ""))
                styles[idx] = "color: #00d4aa" if val >= 0 else "color: #ff4757"
            except Exception:
                pass
        return styles

    st.dataframe(
        df_disp.style.apply(style_wl, axis=1),
        hide_index=True,
        use_container_width=True,
    )
    st.caption("🟢 HIGH — prices from yfinance · 🟡 MEDIUM — 200SMA may use placeholder history")

    # AI notes per ticker
    st.markdown("---")
    st.markdown("#### AI Analysis Notes")

    for _, row in watchlist_df.iterrows():
        ticker = row["ticker"]
        note = notes_dict.get(ticker, f"No AI note available for {ticker}. 🟡 MEDIUM")
        chg_color = "#00d4aa" if row["chg_1d"] >= 0 else "#ff4757"

        st.markdown(
            f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
            padding:12px 16px;margin-bottom:10px;'>
            <div style='display:flex;justify-content:space-between;margin-bottom:6px;'>
              <div>
                <span style='color:#00d4aa;font-family:monospace;font-weight:bold;'>{ticker}</span>
                <span style='color:#555570;font-size:12px;margin-left:10px;'>{row["name"]}</span>
              </div>
              <div>
                <span style='color:#e8e8e8;font-family:monospace;'>${row["price"]:.2f}</span>
                <span style='color:{chg_color};font-size:12px;margin-left:8px;'>
                  {row["chg_1d"]:+.2f}%</span>
              </div>
            </div>
            <div style='color:#e8e8e8;font-size:13px;'>{note}</div>
            </div>""",
            unsafe_allow_html=True,
        )

    # Sparkline charts
    with st.expander("📈 Price Charts (6M)"):
        tickers_to_chart = ["GLD", "TLT", "HYG", "IWM"]
        chart_cols = st.columns(2)
        for i, ticker in enumerate(tickers_to_chart):
            hist = fetch_history(ticker, period="6mo")
            if hist is not None and not hist.empty:
                with chart_cols[i % 2]:
                    fig = go.Figure(go.Scatter(
                        x=hist.index, y=hist["Close"],
                        mode="lines",
                        line=dict(color="#00d4aa" if hist["Close"].iloc[-1] >= hist["Close"].iloc[0] else "#ff4757",
                                  width=1.5),
                        fill="tozeroy",
                        fillcolor="rgba(0,212,170,0.05)",
                    ))
                    fig.update_layout(
                        title=dict(text=ticker, font=dict(color="#e8e8e8", size=13)),
                        paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
                        font=dict(color="#e8e8e8"),
                        height=180,
                        margin=dict(t=30, b=10, l=40, r=10),
                        showlegend=False,
                        yaxis=dict(gridcolor="#1e1e2e"),
                        xaxis=dict(gridcolor="#1e1e2e"),
                    )
                    st.plotly_chart(fig, use_container_width=True)
