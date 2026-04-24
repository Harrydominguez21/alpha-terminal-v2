"""Module 7: AI News Analyst"""
import streamlit as st
from engine.data_fetcher import PORTFOLIO_TICKERS
from engine.ai_engine import get_news_analysis


def _impact_badge(level: str) -> str:
    configs = {
        "POSITIVE": ("#00d4aa", "#0a1a14"),
        "NEGATIVE": ("#ff4757", "#1a0a0a"),
        "NEUTRAL":  ("#555570", "#12121a"),
    }
    bg, text_bg = configs.get(level.upper(), configs["NEUTRAL"])
    return (
        f"<span style='background:{bg};color:#0a0a0f;"
        f"padding:2px 8px;border-radius:4px;font-size:11px;font-weight:bold;'>{level}</span>"
    )


def render():
    from engine import ai_engine as _ae

    col_hdr, col_btn = st.columns([4, 1])
    with col_hdr:
        st.markdown("### 📰 AI News Analyst")
    with col_btn:
        if st.button("🔄 Refresh", use_container_width=True):
            _ae._ai_cache.pop("news_analysis", None)
            _ae._ai_cache_ttl.pop("news_analysis", None)
            st.rerun()

    portfolio_tickers = PORTFOLIO_TICKERS + ["BRK-B"]
    clean_tickers = [t.replace("-", ".").replace("BRK.B", "BRK-B") for t in PORTFOLIO_TICKERS]

    with st.spinner("Fetching news & AI analysis..."):
        news_items = get_news_analysis(clean_tickers)

    if not news_items:
        st.info("No news available. Set ANTHROPIC_API_KEY for live AI-powered news analysis.")
        return

    # Filter controls
    col1, col2 = st.columns([2, 1])
    with col1:
        filter_impact = st.multiselect(
            "Filter by impact",
            ["POSITIVE", "NEGATIVE", "NEUTRAL"],
            default=["POSITIVE", "NEGATIVE", "NEUTRAL"],
        )
    with col2:
        show_count = st.selectbox("Show", [5, 10, 20], index=0)

    filtered = [n for n in news_items if n.get("impact_level", "NEUTRAL").upper() in filter_impact]
    filtered = filtered[:show_count]

    if not filtered:
        st.info("No items match current filters.")
        return

    for item in filtered:
        impact_level = item.get("impact_level", "NEUTRAL").upper()
        border_colors = {"POSITIVE": "#00d4aa", "NEGATIVE": "#ff4757", "NEUTRAL": "#555570"}
        border = border_colors.get(impact_level, "#555570")

        tickers = item.get("tickers", [])
        ticker_tags = " ".join(
            [f"<span style='background:#1e1e2e;color:#e8e8e8;padding:2px 6px;"
             f"border-radius:3px;font-size:11px;font-family:monospace;'>{t}</span>"
             for t in tickers]
        )
        confidence = item.get("confidence", "🟡 MEDIUM")

        st.markdown(
            f"""<div style='background:#12121a;border:1px solid #1e1e2e;
            border-left:3px solid {border};border-radius:8px;padding:14px 16px;margin-bottom:12px;'>
            <div style='display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:8px;'>
              <div style='flex:1;'>
                <span style='color:#e8e8e8;font-size:14px;font-weight:600;'>{item.get("headline","")}</span>
              </div>
              <div style='margin-left:16px;white-space:nowrap;'>
                {_impact_badge(impact_level)}
              </div>
            </div>
            <div style='color:#555570;font-size:12px;margin-bottom:8px;'>
              {item.get("source","Unknown")} · {item.get("time","—")}
              &nbsp;&nbsp;{ticker_tags}
            </div>
            <div style='color:#e8e8e8;font-size:13px;line-height:1.5;border-top:1px solid #1e1e2e;padding-top:8px;'>
              <span style='color:#555570;font-size:11px;'>PORTFOLIO IMPACT: </span>
              {item.get("impact","")}
              <span style='margin-left:8px;'>{confidence}</span>
            </div>
            </div>""",
            unsafe_allow_html=True,
        )

    st.markdown("")
    ai_active = "Live AI + web_search" if len(news_items) > 5 else "Placeholder data"
    st.caption(
        f"News analysis: {ai_active} | "
        "Impact tags: 🟢 HIGH (live data) · 🟡 MEDIUM (inferred) · 🔴 UNVALIDATED (hypothesis)"
    )
