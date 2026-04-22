"""Module 2: Portfolio Command Center"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from engine.data_fetcher import fetch_portfolio_data
from engine.ai_engine import get_portfolio_signals, VALUATION_ANCHORS
from engine import database as db


def _color_val(val, positive_good=True):
    if isinstance(val, (int, float)):
        if val > 0:
            return "color: #00d4aa" if positive_good else "color: #ff4757"
        elif val < 0:
            return "color: #ff4757" if positive_good else "color: #00d4aa"
    return "color: #e8e8e8"


def render(regime: str = "NEUTRAL"):
    st.markdown("### 💼 Portfolio Command Center")

    positions = db.get_positions()
    if positions.empty:
        st.warning("No positions found. Database initializing...")
        return

    portfolio_df = fetch_portfolio_data(positions)
    signals = get_portfolio_signals(portfolio_df, regime)

    total_mv = portfolio_df["market_value"].sum()
    total_pnl = portfolio_df["pnl"].sum()
    total_cost = (portfolio_df["avg_cost"] * portfolio_df["shares"]).sum()
    total_pnl_pct = (total_pnl / total_cost * 100) if total_cost else 0

    # Summary metrics
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Portfolio Value", f"${total_mv:,.0f}")
    c2.metric("Total P&L", f"${total_pnl:+,.0f}", f"{total_pnl_pct:+.2f}%")
    c3.metric("Positions", str(len(portfolio_df)))
    c4.metric("Regime", regime)

    st.markdown("---")

    CASH_TICKERS = {"SPAXX"}

    # Main table
    display_rows = []
    for _, row in portfolio_df.iterrows():
        ticker = row["ticker"]
        is_cash = ticker in CASH_TICKERS
        weight = (row["market_value"] / total_mv * 100) if total_mv else 0
        anchor = VALUATION_ANCHORS.get(ticker.replace(".", "-"), "—")
        sig = signals.get(ticker, "HOLD 🟡")

        # Override display for cash/MM rows
        if is_cash:
            anchor = "Capital preservation"
            price_str = "$1.00"
            day_chg_str = "—"
        else:
            price_str = f"${row['current_price']:.2f}"
            day_chg_str = f"{row['day_chg_pct']:+.2f}%"

        display_rows.append({
            "Ticker":         ticker,
            "Shares":         f"{row['shares']:.0f}",
            "Avg Cost":       f"${row['avg_cost']:.2f}",
            "Price":          price_str,
            "Day Chg":        day_chg_str,
            "Mkt Value":      f"${row['market_value']:,.0f}",
            "P&L $":          f"${row['pnl']:+,.0f}",
            "P&L %":          f"{row['pnl_pct']:+.2f}%",
            "Weight":         f"{weight:.1f}%",
            "AI Signal":      sig,
            "Valuation":      anchor,
        })

    df_display = pd.DataFrame(display_rows)

    def style_row(row):
        styles = [""] * len(row)
        # Color Day Chg
        try:
            chg_idx = df_display.columns.get_loc("Day Chg")
            val = float(row["Day Chg"].replace("%", "").replace("+", ""))
            styles[chg_idx] = "color: #00d4aa" if val >= 0 else "color: #ff4757"
        except Exception:
            pass
        # Color P&L %
        try:
            pct_idx = df_display.columns.get_loc("P&L %")
            val = float(row["P&L %"].replace("%", "").replace("+", ""))
            styles[pct_idx] = "color: #00d4aa" if val >= 0 else "color: #ff4757"
        except Exception:
            pass
        return styles

    st.dataframe(
        df_display.style.apply(style_row, axis=1),
        use_container_width=True,
        hide_index=True,
    )

    # Position size warning (cash/MM rows excluded from concentration check)
    equity_df = portfolio_df[~portfolio_df["ticker"].isin(CASH_TICKERS)]
    over_limit = equity_df[equity_df["market_value"] / total_mv > 0.20] if total_mv else pd.DataFrame()
    if not over_limit.empty:
        for _, r in over_limit.iterrows():
            wt = r["market_value"] / total_mv * 100
            st.warning(f"⚠️ {r['ticker']} at {wt:.1f}% — exceeds 20% single-name limit")

    # Edit positions
    with st.expander("✏️ Edit Positions"):
        with st.form("edit_position"):
            cols = st.columns(5)
            ticker_in = cols[0].text_input("Ticker").upper()
            shares_in = cols[1].number_input("Shares", min_value=0.0, step=1.0)
            cost_in = cols[2].number_input("Avg Cost $", min_value=0.0, step=0.01)
            notes_in = cols[3].text_input("Notes")
            submitted = st.form_submit_button("Save")
            if submitted and ticker_in:
                db.upsert_position(ticker_in, shares_in, cost_in, notes_in)
                st.success(f"✅ {ticker_in} updated")
                st.rerun()

        st.markdown("**Remove position:**")
        del_ticker = st.selectbox("Select ticker to remove", [""] + portfolio_df["ticker"].tolist())
        if st.button("🗑️ Remove") and del_ticker:
            db.delete_position(del_ticker)
            st.success(f"Removed {del_ticker}")
            st.rerun()

    # Mini sparkline chart
    with st.expander("📈 Portfolio Composition"):
        pie_df = portfolio_df[portfolio_df["market_value"] > 0]
        fig = go.Figure(go.Pie(
            labels=pie_df["ticker"],
            values=pie_df["market_value"],
            hole=0.4,
            marker=dict(
                colors=["#00d4aa", "#ffa502", "#ff4757", "#5352ed", "#70a1ff",
                        "#eccc68", "#ff6b81", "#a29bfe", "#74b9ff"],
            ),
            textinfo="label+percent",
            textfont=dict(color="#e8e8e8"),
        ))
        fig.update_layout(
            paper_bgcolor="#12121a",
            plot_bgcolor="#12121a",
            font=dict(color="#e8e8e8"),
            showlegend=False,
            margin=dict(t=20, b=20, l=20, r=20),
            height=350,
        )
        st.plotly_chart(fig, use_container_width=True)
