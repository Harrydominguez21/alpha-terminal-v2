"""Module 12: Natural Language Query Interface"""
import streamlit as st
from engine.data_fetcher import fetch_macro_data, fetch_portfolio_data, fetch_fear_greed_inputs
from engine.ai_engine import answer_query, detect_regime, get_client
from engine import database as db


_EXAMPLE_QUERIES = [
    "What's my biggest risk right now?",
    "Should I add to NVDA here?",
    "Is the yield curve signal still valid?",
    "What regime are we in and what does it mean for my portfolio?",
    "Which positions are most exposed to a rate spike?",
    "Give me a bear case for my current portfolio",
    "What's the VIX telling us today?",
    "Should I hedge or reduce exposure before next FOMC?",
]


def render(fg_score: float = 50.0):
    st.markdown("### 🔍 Natural Language Query")
    st.caption("Ask anything about your portfolio, market conditions, or strategy.")

    # Quick example buttons
    st.markdown("**Quick queries:**")
    cols = st.columns(4)
    selected_example = None
    for i, ex in enumerate(_EXAMPLE_QUERIES):
        with cols[i % 4]:
            if st.button(ex[:35] + ("..." if len(ex) > 35 else ""), key=f"ex_{i}",
                         use_container_width=True):
                selected_example = ex

    st.markdown("---")

    # Query input
    if "query_history" not in st.session_state:
        st.session_state.query_history = []

    default_val = selected_example or ""
    question = st.text_input(
        "Ask a question",
        value=default_val,
        placeholder="e.g. What is my current portfolio beta and how does it compare to historical averages?",
        key="nl_query_input",
    )

    col1, col2 = st.columns([1, 4])
    with col1:
        submit = st.button("🔍 Ask", use_container_width=True)

    if submit and question:
        with st.spinner("AI analyzing..."):
            # Build context
            macro = fetch_macro_data()
            fg = fetch_fear_greed_inputs()
            positions = db.get_positions()
            portfolio_df = fetch_portfolio_data(positions) if not positions.empty else None
            regime_info = detect_regime(
                macro.get("VIX", 20),
                macro.get("spread_10_2", 0),
                fg.get("composite", 50),
            )

            portfolio_summary = ""
            if portfolio_df is not None and not portfolio_df.empty:
                total_mv = portfolio_df["market_value"].sum()
                top_holdings = portfolio_df.nlargest(3, "market_value")
                portfolio_summary = (
                    f"Total value: ${total_mv:,.0f}. "
                    f"Top holdings: {', '.join(top_holdings['ticker'].tolist())}. "
                    f"P&L: ${portfolio_df['pnl'].sum():+,.0f}."
                )

            context = {
                "macro":             macro,
                "fg_score":          fg.get("composite", 50),
                "regime":            regime_info["regime"],
                "portfolio_summary": portfolio_summary,
            }

            answer = answer_query(question, context)

        # Display answer
        ai_available = get_client() is not None
        source_note = "🟢 HIGH — Claude AI with live data" if ai_available else "🟡 MEDIUM — rule-based fallback"

        st.markdown(
            f"""<div style='background:#12121a;border:1px solid #00d4aa;border-radius:8px;
            padding:20px;margin-bottom:16px;'>
            <div style='color:#555570;font-size:11px;margin-bottom:8px;'>AI RESPONSE · {source_note}</div>
            <div style='color:#e8e8e8;font-size:15px;line-height:1.7;'>
              {answer.replace(chr(10), "<br>")}
            </div>
            </div>""",
            unsafe_allow_html=True,
        )

        # Add to history
        st.session_state.query_history.insert(0, {
            "question": question,
            "answer":   answer,
        })

    # Context panel
    with st.expander("📊 Dashboard Context (used by AI)"):
        macro = fetch_macro_data()
        fg = fetch_fear_greed_inputs()
        regime_info = detect_regime(
            macro.get("VIX", 20),
            macro.get("spread_10_2", 0),
            fg.get("composite", 50),
        )
        col_a, col_b, col_c, col_d = st.columns(4)
        col_a.metric("Regime", regime_info["regime"])
        col_b.metric("VIX", f"{macro.get('VIX',0):.1f}")
        col_c.metric("F&G Score", f"{fg.get('composite',50):.0f}/100")
        col_d.metric("10Y Yield", f"{macro.get('yield_10y',4.5):.2f}%")

        positions = db.get_positions()
        if not positions.empty:
            portfolio_df = fetch_portfolio_data(positions)
            total_mv = portfolio_df["market_value"].sum()
            st.markdown(f"**Portfolio:** {len(portfolio_df)} positions · ${total_mv:,.0f} total value")

    # Query history
    if st.session_state.query_history:
        st.markdown("---")
        st.markdown("#### Query History")
        with st.expander(f"View {len(st.session_state.query_history)} previous queries"):
            for i, item in enumerate(st.session_state.query_history[:10]):
                st.markdown(
                    f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:6px;
                    padding:12px;margin-bottom:10px;'>
                    <div style='color:#555570;font-size:11px;margin-bottom:6px;'>Q: {item["question"]}</div>
                    <div style='color:#e8e8e8;font-size:13px;'>
                      {item["answer"][:400]}{'...' if len(item["answer"]) > 400 else ''}</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
            if st.button("🗑️ Clear History"):
                st.session_state.query_history = []
                st.rerun()
