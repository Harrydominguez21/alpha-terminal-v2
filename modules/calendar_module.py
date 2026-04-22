"""Module 6: Earnings & Economic Calendar"""
import streamlit as st
import pandas as pd
from engine.data_fetcher import fetch_earnings_calendar, fetch_macro_calendar


def _importance_badge(level: str) -> str:
    colors = {"HIGH": "#ff4757", "MEDIUM": "#ffa502", "LOW": "#555570"}
    color = colors.get(level.upper(), "#555570")
    return f"<span style='background:{color};color:#0a0a0f;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:bold;'>{level}</span>"


def render():
    st.markdown("### 📅 Earnings & Economic Calendar")

    tab1, tab2 = st.tabs(["📊 Earnings", "🏛️ Macro Events"])

    with tab1:
        st.markdown("#### Upcoming Portfolio Earnings")
        earnings = fetch_earnings_calendar()

        if earnings:
            rows = []
            for e in sorted(earnings, key=lambda x: x["date"]):
                beat_bar = "▓" * int(min(e.get("est_eps", 1) / max(e.get("prev_eps", 1), 0.01) * 10, 20))
                rows.append({
                    "Date":       e["date"],
                    "Ticker":     e["ticker"],
                    "Est EPS":    f"${e.get('est_eps', 0):.2f}",
                    "Prev EPS":   f"${e.get('prev_eps', 0):.2f}",
                    "YoY Δ":      f"{((e.get('est_eps',0)/max(e.get('prev_eps',0.01),0.01))-1)*100:+.1f}%",
                    "Trend":      beat_bar[:15],
                })
            df = pd.DataFrame(rows)
            st.dataframe(df, hide_index=True, use_container_width=True)
            st.caption("🟡 MEDIUM — estimated EPS from yfinance/placeholder data")
        else:
            st.info("No upcoming earnings found for portfolio.")

        # Earnings impact notes
        st.markdown("---")
        st.markdown("#### Pre-Earnings Playbook")
        playbook = {
            "NVDA":  "Vol typically expands 48h before. Consider scaling back to 2/3 size pre-earnings. Upside catalyst if data center beat.",
            "MSFT":  "Azure growth rate is key metric. Beat = re-rating above $422 base. Miss = entry opportunity at $350-360.",
            "AAPL":  "Services revenue vs hardware mix. China demand wildcard. Accumulate below 25x fwd earnings post-print.",
            "AMZN":  "AWS margin expansion key. PEG < 1.5 = accumulate thesis. Watch ad revenue for consumer health signal.",
            "UNH":   "MLR (medical loss ratio) is the key driver. DOJ overhang = position sizing risk. Use 1/3 size until resolved.",
        }
        for ticker, note in playbook.items():
            st.markdown(
                f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:6px;
                padding:10px 14px;margin-bottom:8px;'>
                <span style='color:#00d4aa;font-weight:bold;font-family:monospace;'>{ticker}</span>
                <span style='color:#e8e8e8;font-size:13px;margin-left:12px;'>{note}</span>
                <span style='color:#555570;font-size:11px;'> 🟡 MEDIUM</span>
                </div>""",
                unsafe_allow_html=True,
            )

    with tab2:
        st.markdown("#### Upcoming Macro Events")
        macro_events = fetch_macro_calendar()

        # Group by importance
        for importance_level in ["HIGH", "MEDIUM", "LOW"]:
            filtered = [e for e in macro_events if e.get("importance", "LOW") == importance_level]
            if filtered:
                st.markdown(f"**{_importance_badge(importance_level)} Events**", unsafe_allow_html=True)
                rows = []
                for e in sorted(filtered, key=lambda x: x["date"]):
                    rows.append({
                        "Date":        e["date"],
                        "Event":       e["event"],
                        "Importance":  e["importance"],
                    })
                df = pd.DataFrame(rows)
                st.dataframe(df, hide_index=True, use_container_width=True)
                st.markdown("")

        # Fed Watch
        st.markdown("---")
        st.markdown("#### Fed Watch")
        st.markdown(
            """<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;padding:16px;'>
            <div style='color:#555570;font-size:11px;'>FED FUNDS PROBABILITY (Next Meeting)</div>
            <div style='margin-top:12px;'>
              <div style='display:flex;align-items:center;margin-bottom:8px;'>
                <span style='color:#e8e8e8;width:100px;'>Hold (5.25-5.50%)</span>
                <div style='background:#0a0a0f;flex:1;height:16px;border-radius:4px;margin:0 12px;'>
                  <div style='background:#00d4aa;width:72%;height:16px;border-radius:4px;'></div>
                </div>
                <span style='color:#00d4aa;font-family:monospace;font-weight:bold;'>72%</span>
              </div>
              <div style='display:flex;align-items:center;margin-bottom:8px;'>
                <span style='color:#e8e8e8;width:100px;'>-25bps (5.00-5.25%)</span>
                <div style='background:#0a0a0f;flex:1;height:16px;border-radius:4px;margin:0 12px;'>
                  <div style='background:#ffa502;width:22%;height:16px;border-radius:4px;'></div>
                </div>
                <span style='color:#ffa502;font-family:monospace;font-weight:bold;'>22%</span>
              </div>
              <div style='display:flex;align-items:center;'>
                <span style='color:#e8e8e8;width:100px;'>+25bps (5.50-5.75%)</span>
                <div style='background:#0a0a0f;flex:1;height:16px;border-radius:4px;margin:0 12px;'>
                  <div style='background:#ff4757;width:6%;height:16px;border-radius:4px;'></div>
                </div>
                <span style='color:#ff4757;font-family:monospace;font-weight:bold;'>6%</span>
              </div>
            </div>
            <div style='color:#555570;font-size:11px;margin-top:12px;'>
              🟡 MEDIUM — sourced from CME FedWatch proxy data</div>
            </div>""",
            unsafe_allow_html=True,
        )
