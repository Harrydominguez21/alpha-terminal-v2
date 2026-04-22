"""Module 3: Portfolio Risk Analytics"""
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from engine.data_fetcher import fetch_history, fetch_portfolio_data, PORTFOLIO_TICKERS
from engine import database as db


def _compute_beta(returns: pd.Series, mkt_returns: pd.Series) -> float:
    cov = returns.cov(mkt_returns)
    var = mkt_returns.var()
    return cov / var if var else 1.0


def _to_series(x) -> pd.Series:
    """Safely convert yfinance output to a pandas Series.

    yfinance >= 0.2.28 may return a single-column DataFrame for hist["Close"].
    Using .squeeze() on a (1, 1) DataFrame produces a numpy scalar, which
    breaks .pct_change(). Using .iloc[:, 0] always returns a Series.
    """
    if isinstance(x, pd.DataFrame):
        return x.iloc[:, 0]
    if isinstance(x, pd.Series):
        return x
    return pd.Series(dtype=float)


def render():
    st.markdown("### 🛡️ Portfolio Risk Analytics")

    positions = db.get_positions()
    if positions.empty:
        st.info("No positions to analyze.")
        return

    portfolio_df = fetch_portfolio_data(positions)
    total_mv = portfolio_df["market_value"].sum()

    # ── Concentration ──────────────────────────────────────────────────────
    st.markdown("#### Concentration & Weight")
    weights = portfolio_df.set_index("ticker")["market_value"] / total_mv

    fig_bar = go.Figure(go.Bar(
        x=weights.index,
        y=weights.values * 100,
        marker_color=["#ff4757" if w > 0.20 else "#00d4aa" for w in weights.values],
        text=[f"{w*100:.1f}%" for w in weights.values],
        textposition="outside",
    ))
    fig_bar.add_hline(y=20, line_dash="dash", line_color="#ffa502",
                      annotation_text="20% limit", annotation_font_color="#ffa502")
    fig_bar.update_layout(
        paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
        font=dict(color="#e8e8e8"), height=280,
        yaxis_title="Weight %", xaxis_title="",
        margin=dict(t=20, b=20, l=20, r=20),
    )
    st.plotly_chart(fig_bar, use_container_width=True)

    hhi = (weights ** 2).sum()
    st.caption(f"HHI Concentration Index: {hhi:.3f} (>0.15 = concentrated) 🟢 HIGH")

    # ── Correlation Heatmap ────────────────────────────────────────────────
    st.markdown("#### Correlation Heatmap (1Y Daily Returns)")

    # Fixed-NAV instruments (money-market funds) have no meaningful return series
    FIXED_NAV = {"SPAXX"}

    tickers = portfolio_df["ticker"].tolist()
    returns_dict = {}
    for ticker in tickers:
        if ticker in FIXED_NAV:
            continue
        yf_t = ticker.replace(".", "-")
        hist = fetch_history(yf_t, period="1y")
        if hist is not None and not hist.empty:
            close = _to_series(hist["Close"])
            if not isinstance(close, pd.Series) or len(close) < 2:
                continue
            ret = close.pct_change().dropna()
            if not ret.empty:
                returns_dict[ticker] = ret

    if len(returns_dict) >= 2:
        ret_df = pd.DataFrame(returns_dict).dropna()
        corr = ret_df.corr()

        fig_heat = go.Figure(go.Heatmap(
            z=corr.values,
            x=corr.columns.tolist(),
            y=corr.index.tolist(),
            colorscale=[
                [0.0, "#ff4757"], [0.5, "#12121a"], [1.0, "#00d4aa"]
            ],
            zmin=-1, zmax=1,
            text=np.round(corr.values, 2),
            texttemplate="%{text}",
            textfont={"size": 10},
        ))
        fig_heat.update_layout(
            paper_bgcolor="#12121a", plot_bgcolor="#12121a",
            font=dict(color="#e8e8e8"),
            height=400, margin=dict(t=20, b=20, l=20, r=20),
        )
        st.plotly_chart(fig_heat, use_container_width=True)
        st.caption("🟢 HIGH — computed from live 1Y daily returns")
    else:
        st.info("Insufficient history for correlation matrix.")

    # ── Beta ──────────────────────────────────────────────────────────────
    st.markdown("#### Portfolio Beta vs SPY")

    spy_hist = fetch_history("SPY", period="1y")
    betas = {}
    if spy_hist is not None and not spy_hist.empty:
        spy_close = _to_series(spy_hist["Close"])
        if isinstance(spy_close, pd.Series) and len(spy_close) >= 2:
            spy_ret = spy_close.pct_change().dropna()
            for ticker, ret_series in returns_dict.items():
                left, right = ret_series.align(spy_ret, join="inner")
                left = _to_series(left) if isinstance(left, pd.DataFrame) else left
                right = _to_series(right) if isinstance(right, pd.DataFrame) else right
                left, right = left.dropna(), right.dropna()
                left, right = left.align(right, join="inner")
                if len(left) > 20:
                    betas[ticker] = round(_compute_beta(left, right), 2)
        if betas:
            wt_beta = sum(betas.get(t, 1.0) * weights.get(t, 0) for t in tickers)
            beta_df = pd.DataFrame(
                [{"Ticker": k, "Beta": v, "Weight": f"{weights.get(k,0)*100:.1f}%"}
                 for k, v in betas.items()]
            )
            col1, col2 = st.columns([2, 1])
            with col1:
                st.dataframe(beta_df, hide_index=True, use_container_width=True)
            with col2:
                st.metric("Portfolio Beta", f"{wt_beta:.2f}")
                if wt_beta > 1.2:
                    st.warning("High beta — consider hedges in caution regime")
                elif wt_beta < 0.8:
                    st.info("Defensive beta — may underperform in strong rally")
            st.caption("🟢 HIGH — computed from 1Y daily returns vs SPY")

    # ── QQQ Correlation ───────────────────────────────────────────────────
    st.markdown("#### Portfolio Correlation to QQQ")

    qqq_hist = fetch_history("QQQ", period="1y")
    if qqq_hist is not None and not qqq_hist.empty and len(returns_dict) >= 2:
        qqq_close = _to_series(qqq_hist["Close"])
        if not isinstance(qqq_close, pd.Series) or len(qqq_close) < 2:
            qqq_hist = None  # Disable QQQ section if data is bad
    if qqq_hist is not None and not qqq_hist.empty and len(returns_dict) >= 2:
        qqq_ret = _to_series(qqq_hist["Close"]).pct_change().dropna()

        # Compute portfolio weighted daily returns
        port_ret = None
        for ticker, ret_series in returns_dict.items():
            w = float(weights.get(ticker, 0))
            aligned = ret_series.reindex(qqq_ret.index).fillna(0) * w
            port_ret = aligned if port_ret is None else port_ret.add(aligned, fill_value=0)

        if port_ret is not None and len(port_ret.dropna()) > 20:
            p_aligned, q_aligned = port_ret.align(qqq_ret, join="inner")
            if len(p_aligned) > 20:
                qqq_corr = float(p_aligned.corr(q_aligned))
                corr_color = "#ff4757" if qqq_corr > 0.85 else ("#ffa502" if qqq_corr > 0.70 else "#00d4aa")
                c_corr1, c_corr2 = st.columns([2, 2])
                with c_corr1:
                    st.metric("Portfolio ↔ QQQ Correlation", f"{qqq_corr:.2f}")
                with c_corr2:
                    if qqq_corr > 0.85:
                        st.warning(
                            f"⚠️ High QQQ correlation ({qqq_corr:.2f} > 0.85) — "
                            "limited diversification vs Nasdaq"
                        )
                    elif qqq_corr > 0.70:
                        st.info(f"QQQ correlation {qqq_corr:.2f} — moderate tech exposure")
                    else:
                        st.success(f"✅ QQQ correlation {qqq_corr:.2f} — good diversification")
                st.caption("🟢 HIGH — computed from 1Y daily weighted portfolio returns vs QQQ")
    else:
        st.caption("Insufficient return data to compute QQQ correlation.")

    # ── Sector Exposure ───────────────────────────────────────────────────
    st.markdown("#### Sector Exposure")

    TICKER_TO_SECTOR = {
        "AAPL": "Technology",   "AMZN": "Cons Discret",  "BRK-B": "Financials",
        "MSFT": "Technology",   "NVDA": "Technology",    "O":     "Real Estate",
        "SPAXX": "Cash",        "TSLA": "Cons Discret",  "UNH":   "Health Care",
        "VTI":  "Diversified",
    }
    SECTOR_COLORS = {
        "Technology": "#00d4aa",   "Cons Discret": "#ffa502",
        "Financials": "#4ecdc4",   "Health Care":  "#ff6b6b",
        "Real Estate": "#a29bfe",  "Cash":         "#dfe6e9",
        "Diversified": "#74b9ff",  "Other":        "#636e72",
    }

    sector_allocs: dict = {}
    for _, prow in portfolio_df.iterrows():
        sector = TICKER_TO_SECTOR.get(prow["ticker"], "Other")
        sector_allocs[sector] = sector_allocs.get(sector, 0) + float(prow["market_value"])

    s_total = sum(sector_allocs.values())
    if s_total > 0:
        sector_pcts = {k: v / s_total * 100
                       for k, v in sorted(sector_allocs.items(), key=lambda x: x[1], reverse=True)}

        fig_sector = go.Figure()
        for sector, pct in sector_pcts.items():
            fig_sector.add_trace(go.Bar(
                y=["Portfolio"],
                x=[pct],
                name=f"{sector} {pct:.1f}%",
                orientation="h",
                marker_color=SECTOR_COLORS.get(sector, "#636e72"),
            ))
        fig_sector.update_layout(
            barmode="stack",
            paper_bgcolor="#12121a", plot_bgcolor="#0a0a0f",
            font=dict(color="#e8e8e8"),
            height=110, margin=dict(t=10, b=60, l=10, r=10),
            legend=dict(orientation="h", y=-0.8, x=0, font=dict(size=10)),
            xaxis=dict(title="Portfolio %", gridcolor="#1e1e2e"),
            yaxis=dict(visible=False),
        )
        st.plotly_chart(fig_sector, use_container_width=True)

        dominant = [(k, v) for k, v in sector_pcts.items() if v > 50 and k not in ("Cash", "Diversified")]
        if dominant:
            for sec, pct in dominant:
                st.warning(f"⚠️ {sec} at {pct:.1f}% — exceeds 50% sector concentration limit")
        else:
            st.caption("✅ No single sector exceeds 50% 🟢 HIGH")

    # ── Stress Scenarios ──────────────────────────────────────────────────
    st.markdown("#### Stress Scenarios")

    scenarios = {
        "2020 COVID Crash (-34%)":     -0.34,
        "2022 Rate Shock (-25%)":      -0.25,
        "2018 Q4 Correction (-20%)":   -0.20,
        "Mild Drawdown (-10%)":        -0.10,
        "Shallow Correction (-5%)":    -0.05,
        "Bull Rally (+15%)":           +0.15,
    }

    stress_rows = []
    for scenario, shock in scenarios.items():
        est_pnl = total_mv * shock
        stress_rows.append({
            "Scenario":      scenario,
            "SPX Shock":     f"{shock*100:+.0f}%",
            "Est P&L":       f"${est_pnl:+,.0f}",
            "Est Port Δ":    f"{shock*100:+.1f}%",
        })

    st.dataframe(pd.DataFrame(stress_rows), hide_index=True, use_container_width=True)
    st.caption("🟡 MEDIUM — simplified 1:1 beta stress (assumes portfolio tracks SPX)")

    # ── Risk Alerts ───────────────────────────────────────────────────────
    st.markdown("#### Risk Alerts")
    alerts = []
    if hhi > 0.15:
        alerts.append(f"🔴 High concentration (HHI {hhi:.3f}) — top holdings dominate portfolio")
    over = weights[weights > 0.20]
    for t, w in over.items():
        alerts.append(f"🔴 {t} at {w*100:.1f}% — exceeds 20% single-name limit")
    if alerts:
        for a in alerts:
            st.error(a)
    else:
        st.success("✅ No concentration breaches detected 🟢 HIGH")
