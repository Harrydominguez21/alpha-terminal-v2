"""Calibration Monitor — reliability diagram and rolling Brier score (Packet 02)."""
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from engine import database as db


def render():
    st.markdown("#### 📊 Calibration Monitor")
    st.caption("Tracks AI probability predictions vs actual outcomes using Brier scoring.")

    journal_df = db.get_trade_journal()
    if journal_df.empty:
        st.info("No trade data yet. Log AI-generated ideas to populate calibration data.")
        return

    closed = journal_df[journal_df["status"] == "closed"].copy()
    if closed.empty:
        st.info("No closed trades yet. Close trades to see calibration data.")
        return

    # Need posterior_probability column
    if "posterior_probability" not in closed.columns:
        st.info("Calibration data requires Packet 02 AI traces. Log new ideas and close them.")
        return

    trades_with_p = closed[closed["posterior_probability"].notna()].copy()
    trades_with_brier = closed[closed["brier_score"].notna()].copy() if "brier_score" in closed.columns else pd.DataFrame()

    if trades_with_p.empty:
        st.info("No trades with probability predictions yet. Log AI-generated ideas with reasoning traces.")
        return

    trades_with_p["outcome"] = (trades_with_p["actual_pl"].fillna(0) > 0).astype(int)
    trades_with_p["posterior_probability"] = trades_with_p["posterior_probability"].astype(float)

    # ── Summary metrics ───────────────────────────────────────────────────
    n_total = len(trades_with_p)
    if not trades_with_brier.empty:
        avg_brier = trades_with_brier["brier_score"].mean()
        brier_color = "#00d4aa" if avg_brier < 0.15 else "#ffa502" if avg_brier < 0.25 else "#ff4757"
    else:
        avg_brier = None
        brier_color = "#555570"

    m1, m2, m3 = st.columns(3)
    m1.metric("Trades with Predictions", n_total)
    if avg_brier is not None:
        m2.metric("Avg Brier Score", f"{avg_brier:.3f}", help="Lower is better. 0 = perfect, 0.25 = random, 1 = worst.")
    else:
        m2.metric("Avg Brier Score", "—")
    win_rate = trades_with_p["outcome"].mean()
    m3.metric("Actual Win Rate", f"{win_rate:.1%}")

    st.markdown("---")

    # ── Reliability Diagram ───────────────────────────────────────────────
    st.markdown("##### Reliability Diagram")
    st.caption("Predicted probability buckets vs actual win rate. Perfect calibration = on the 45° line.")

    bins = [0.0, 0.2, 0.4, 0.6, 0.8, 1.01]
    bin_labels = ["0–20%", "20–40%", "40–60%", "60–80%", "80–100%"]
    bin_centers = [0.1, 0.3, 0.5, 0.7, 0.9]

    bucket_data = []
    for j, (lo, hi) in enumerate(zip(bins[:-1], bins[1:])):
        mask = (trades_with_p["posterior_probability"] >= lo) & (trades_with_p["posterior_probability"] < hi)
        bucket = trades_with_p[mask]
        if not bucket.empty:
            actual_wr = bucket["outcome"].mean()
            bucket_data.append({
                "label": bin_labels[j],
                "center": bin_centers[j],
                "predicted": bin_centers[j],
                "actual": actual_wr,
                "n": len(bucket),
            })

    if bucket_data:
        bdf = pd.DataFrame(bucket_data)
        # Reference line
        ref_fig = go.Figure()
        ref_fig.add_trace(go.Scatter(
            x=[0, 1], y=[0, 1],
            mode="lines",
            line=dict(color="#555570", dash="dash", width=1),
            name="Perfect Calibration",
        ))
        # Actual points
        ref_fig.add_trace(go.Scatter(
            x=bdf["predicted"],
            y=bdf["actual"],
            mode="markers+lines",
            marker=dict(
                size=bdf["n"].apply(lambda n: min(6 + n * 3, 30)),
                color="#00d4aa",
                line=dict(color="#0a0a0f", width=1),
            ),
            line=dict(color="#00d4aa", width=2),
            text=bdf.apply(lambda r: f"n={r['n']}<br>Predicted: {r['predicted']:.0%}<br>Actual: {r['actual']:.1%}", axis=1),
            hovertemplate="%{text}<extra></extra>",
            name="Actual Win Rate",
        ))
        ref_fig.update_layout(
            paper_bgcolor="#0a0a0f",
            plot_bgcolor="#12121a",
            font=dict(color="#e8e8e8", size=11),
            xaxis=dict(title="Predicted Probability", range=[0, 1], tickformat=".0%", gridcolor="#1e1e2e"),
            yaxis=dict(title="Actual Win Rate", range=[0, 1], tickformat=".0%", gridcolor="#1e1e2e"),
            legend=dict(bgcolor="#0a0a0f", bordercolor="#1e1e2e"),
            margin=dict(l=40, r=20, t=20, b=40),
            height=320,
        )
        st.plotly_chart(ref_fig, use_container_width=True)

        # Calibration table
        bdf_display = bdf.copy()
        bdf_display["Predicted"] = bdf_display["predicted"].apply(lambda x: f"{x:.0%}")
        bdf_display["Actual Win Rate"] = bdf_display["actual"].apply(lambda x: f"{x:.1%}")
        bdf_display["N Trades"] = bdf_display["n"]
        bdf_display["Error"] = (bdf_display["actual"] - bdf_display["predicted"]).apply(lambda x: f"{x:+.1%}")
        st.dataframe(
            bdf_display[["label", "Predicted", "Actual Win Rate", "N Trades", "Error"]].rename(
                columns={"label": "Bucket"}
            ),
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.info("Not enough trades to build reliability diagram (need trades across probability buckets).")

    st.markdown("---")

    # ── Rolling Brier Score ───────────────────────────────────────────────
    st.markdown("##### Rolling Brier Score (30-trade window)")

    if not trades_with_brier.empty and len(trades_with_brier) >= 2:
        brier_series = trades_with_brier.sort_values("brier_computed_at")["brier_score"].astype(float)
        window = min(30, len(brier_series))
        rolling = brier_series.rolling(window=window, min_periods=1).mean().reset_index(drop=True)

        brier_fig = go.Figure()
        # Reference lines
        brier_fig.add_hline(y=0.25, line_dash="dot", line_color="#555570", annotation_text="Random (0.25)")
        brier_fig.add_hline(y=0.10, line_dash="dot", line_color="#00d4aa", annotation_text="Good (0.10)")

        brier_fig.add_trace(go.Scatter(
            x=list(range(1, len(rolling) + 1)),
            y=rolling.tolist(),
            mode="lines+markers",
            line=dict(color="#ffa502", width=2),
            marker=dict(color="#ffa502", size=5),
            name=f"Rolling {window}-trade Brier",
        ))
        brier_fig.update_layout(
            paper_bgcolor="#0a0a0f",
            plot_bgcolor="#12121a",
            font=dict(color="#e8e8e8", size=11),
            xaxis=dict(title="Trade #", gridcolor="#1e1e2e"),
            yaxis=dict(title="Brier Score", range=[0, 0.5], gridcolor="#1e1e2e"),
            margin=dict(l=40, r=20, t=20, b=40),
            height=280,
        )
        st.plotly_chart(brier_fig, use_container_width=True)

        # Interpretation
        last_brier = rolling.iloc[-1]
        if last_brier < 0.10:
            st.success(f"Rolling Brier: {last_brier:.3f} — Excellent calibration 🟢")
        elif last_brier < 0.20:
            st.info(f"Rolling Brier: {last_brier:.3f} — Good calibration 🟡")
        elif last_brier < 0.25:
            st.warning(f"Rolling Brier: {last_brier:.3f} — Near-random — review probability estimates 🟡")
        else:
            st.error(f"Rolling Brier: {last_brier:.3f} — Worse than random — systematic miscalibration 🔴")
    else:
        st.info(
            "Rolling Brier score requires closed trades with Brier scores computed. "
            "Close AI-logged trades to populate this chart."
        )

    st.markdown("---")
    st.caption(
        "Brier score = (predicted_prob - outcome)². "
        "Perfect = 0, random = 0.25, worst = 1.0. "
        "🟡 MEDIUM confidence — sample sizes may be small."
    )
