"""Module 8: Trade Idea Engine with Reasoning Transparency (Packet 02)."""
import html as _html
import json
import re
import streamlit as st
import pandas as pd
from engine.data_fetcher import fetch_macro_data, fetch_portfolio_data, fetch_earnings_calendar
from engine.ai_engine import (
    generate_trade_ideas, detect_regime, get_client, _call_claude, MODEL_ANALYSIS,
)
from engine import database as db
from engine.reasoning_validator import criterion_fires, check_kill_criteria_daily


def _confidence_color(conf: str) -> str:
    if "HIGH" in conf or "🟢" in conf:
        return "#00d4aa"
    elif "MEDIUM" in conf or "🟡" in conf:
        return "#ffa502"
    return "#ff4757"


def _direction_color(direction: str) -> str:
    return "#00d4aa" if direction.upper() == "LONG" else "#ff4757"


def _conf_emoji_to_label(emoji: str) -> str:
    return {"🟢": "HIGH", "🟡": "MEDIUM", "🔴": "UNVALIDATED"}.get(emoji, emoji)


def _render_challenge_chat(node_label: str, node_content: dict, chat_key: str):
    """Render an inline mini-chat for challenging a specific reasoning node."""
    open_key = f"chal_open_{chat_key}"
    resp_key = f"chal_resp_{chat_key}"

    if st.button(f"🔬 Challenge this node", key=f"chal_btn_{chat_key}"):
        st.session_state[open_key] = not st.session_state.get(open_key, False)

    if st.session_state.get(open_key, False):
        st.markdown(
            "<div style='background:#0a0a0f;border-left:2px solid #ffa502;"
            "border-radius:0 4px 4px 0;padding:8px 12px;margin:6px 0;'>",
            unsafe_allow_html=True,
        )
        question = st.text_area(
            "Your challenge or question about this reasoning node:",
            key=f"chal_txt_{chat_key}",
            height=70,
            placeholder=f"e.g. Why is the {node_label} congruent given current vol? What would change this?",
        )
        col_send, col_close = st.columns([1, 4])
        with col_send:
            if st.button("Send", key=f"chal_send_{chat_key}"):
                if question.strip():
                    node_str = json.dumps(node_content, indent=2)
                    system = (
                        "You are a quantitative analyst reviewing a specific reasoning node "
                        "in a trade idea. Be critical, concise, and specific. 3-5 sentences max. "
                        "End with a confidence tag: 🟢 HIGH, 🟡 MEDIUM, or 🔴 UNVALIDATED."
                    )
                    prompt = (
                        f"Reasoning node — {node_label}:\n{node_str}\n\n"
                        f"User challenge: {question}"
                    )
                    with st.spinner("Consulting AI..."):
                        response = _call_claude(prompt, system=system, model=MODEL_ANALYSIS)
                    st.session_state[resp_key] = response or "[AI unavailable]"

        with col_close:
            if st.button("✕ Close", key=f"chal_close_{chat_key}"):
                st.session_state[open_key] = False
                st.session_state.pop(resp_key, None)
                st.rerun()

        if st.session_state.get(resp_key):
            resp_safe = _html.escape(st.session_state[resp_key])
            st.markdown(
                f"<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:4px;"
                f"padding:10px 12px;margin-top:8px;color:#e8e8e8;font-size:12px;line-height:1.6;'>"
                f"{resp_safe}</div>",
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)


def _render_trace_tree(trace: dict, idea_idx: int):
    """Render the full reasoning trace as collapsible expander nodes."""
    if not trace:
        return

    st.markdown(
        "<div style='color:#555570;font-size:11px;letter-spacing:1px;"
        "margin:12px 0 6px;'>REASONING TRACE</div>",
        unsafe_allow_html=True,
    )

    # ── 1. Regime Gate ──────────────────────────────────────────────────────
    rg = trace.get("regime_gate", {})
    rg_conf = rg.get("confidence", "🟡")
    with st.expander(f"{rg_conf} Regime Gate — {rg.get('current_regime', '?')}"):
        cols = st.columns(3)
        cols[0].metric("Regime Score", rg.get("regime_score", "—"))
        cols[1].metric("Congruence", rg.get("congruence", "—").upper())
        cols[2].metric("Confidence", _conf_emoji_to_label(rg_conf))
        if rg.get("override_justification"):
            st.warning(f"Override: {rg['override_justification']}")
        _render_challenge_chat("Regime Gate", rg, f"{idea_idx}_regime_gate")

    # ── 2. Setup Trigger ────────────────────────────────────────────────────
    st_node = trace.get("setup_trigger", {})
    st_conf = st_node.get("confidence", "🟡")
    falsifiable = "✅ Falsifiable" if st_node.get("falsifiable") else "⚠️ Not Falsifiable"
    with st.expander(f"{st_conf} Setup Trigger — {_html.escape(str(st_node.get('condition', '?'))[:60])}"):
        c1, c2, c3 = st.columns(3)
        c1.metric("Current Value", f"{st_node.get('current_value', '—')}")
        c2.metric("Threshold", f"{st_node.get('threshold', '—')}")
        c3.metric("Falsifiable", falsifiable)
        _render_challenge_chat("Setup Trigger", st_node, f"{idea_idx}_setup_trigger")

    # ── 3. Evidence Stack ───────────────────────────────────────────────────
    ev_stack = trace.get("evidence_stack", [])
    total_w = sum(e.get("weight", 0) for e in ev_stack)
    with st.expander(f"📊 Evidence Stack — {len(ev_stack)} items, weight sum {total_w:.2f}"):
        for ev in ev_stack:
            ev_conf = ev.get("confidence", "🟡")
            weight = ev.get("weight", 0)
            bar_w = int(weight * 100)
            claim_safe = _html.escape(str(ev.get("claim", "")))
            st.markdown(
                f"<div style='margin-bottom:8px;'>"
                f"<span style='color:#e8e8e8;font-size:12px;'>{ev_conf} {claim_safe}</span>"
                f"<div style='background:#1e1e2e;border-radius:3px;height:4px;margin-top:4px;'>"
                f"<div style='background:#00d4aa;width:{bar_w}%;height:4px;border-radius:3px;'></div>"
                f"</div><div style='color:#555570;font-size:10px;'>Weight: {weight:.2f}</div></div>",
                unsafe_allow_html=True,
            )
        _render_challenge_chat("Evidence Stack", ev_stack, f"{idea_idx}_evidence_stack")

    # ── 4. Disconfirming Evidence ───────────────────────────────────────────
    disconf = trace.get("disconfirming_evidence", [])
    severity_colors = {"low": "#00d4aa", "moderate": "#ffa502", "high": "#ff4757"}
    has_downgrade = trace.get("confidence_downgrade", False)
    downgrade_note = " ⬇️ Confidence Downgrade" if has_downgrade else ""
    with st.expander(f"⚠️ Disconfirming Evidence — {len(disconf)} items{downgrade_note}"):
        for dc in disconf:
            sev = dc.get("severity", "moderate")
            sev_col = severity_colors.get(sev, "#ffa502")
            dc_conf = dc.get("confidence", "🟡")
            claim_safe = _html.escape(str(dc.get("claim", "")))
            st.markdown(
                f"<div style='background:#12121a;border-left:3px solid {sev_col};"
                f"padding:6px 10px;border-radius:0 4px 4px 0;margin-bottom:6px;'>"
                f"<span style='color:#e8e8e8;font-size:12px;'>{dc_conf} {claim_safe}</span>"
                f"<span style='color:{sev_col};font-size:10px;margin-left:8px;'>"
                f"SEVERITY: {sev.upper()}</span></div>",
                unsafe_allow_html=True,
            )
        if has_downgrade:
            st.warning("1 HIGH-severity disconfirmer → confidence downgraded one level")
        _render_challenge_chat("Disconfirming Evidence", disconf, f"{idea_idx}_disconfirming")

    # ── 5. Base Rate ────────────────────────────────────────────────────────
    br = trace.get("base_rate", {})
    precedent_n = br.get("precedent_n", 0)
    br_label = f"N={precedent_n} precedents" if precedent_n > 0 else "No precedent"
    with st.expander(f"📈 Base Rate — {br_label}"):
        if precedent_n > 0:
            c1, c2 = st.columns(2)
            c1.metric("N Precedents", precedent_n)
            c2.metric("Win Rate", f"{float(br.get('precedent_wr', 0))*100:.1f}%")
            st.caption(f"Source: {br.get('precedent_source', '—')}")
            if br.get("source_ids"):
                ids_str = ", ".join(f"#{i}" for i in br["source_ids"])
                st.caption(f"Journal IDs: {ids_str}")
        else:
            note_safe = _html.escape(str(br.get("note", "No precedent data available.")))
            st.warning(note_safe)
        _render_challenge_chat("Base Rate", br, f"{idea_idx}_base_rate")

    # ── 6. Alternatives Considered ─────────────────────────────────────────
    alts = trace.get("alternatives_considered", [])
    with st.expander(f"🔀 Alternatives Considered — {len(alts)} rejected"):
        for alt in alts:
            ticker_safe = _html.escape(str(alt.get("ticker", "?")))
            reason_safe = _html.escape(str(alt.get("rejected_because", "—")))
            st.markdown(
                f"<div style='background:#0a0a0f;border:1px solid #1e1e2e;border-radius:4px;"
                f"padding:6px 10px;margin-bottom:4px;'>"
                f"<span style='color:#ffa502;font-family:monospace;'>{ticker_safe}</span> "
                f"<span style='color:#555570;font-size:11px;'>rejected:</span> "
                f"<span style='color:#e8e8e8;font-size:12px;'>{reason_safe}</span></div>",
                unsafe_allow_html=True,
            )
        _render_challenge_chat("Alternatives Considered", alts, f"{idea_idx}_alternatives")

    # ── 7. Kill Criteria ────────────────────────────────────────────────────
    kc = trace.get("kill_criteria", [])
    with st.expander(f"💀 Kill Criteria — {len(kc)} pre-registered"):
        for criterion in kc:
            crit_safe = _html.escape(str(criterion))
            st.markdown(
                f"<div style='background:#1a0a0f;border:1px solid #ff4757;border-radius:4px;"
                f"padding:6px 10px;margin-bottom:4px;color:#ff4757;font-size:12px;'>"
                f"🚫 {crit_safe}</div>",
                unsafe_allow_html=True,
            )
        _render_challenge_chat("Kill Criteria", kc, f"{idea_idx}_kill_criteria")

    # ── 8. Catalyst Path ────────────────────────────────────────────────────
    cp = trace.get("catalyst_path", {})
    with st.expander(f"🗓️ Catalyst Path — {cp.get('expected_holding_period_days', '?')}d hold"):
        c1, c2, c3 = st.columns(3)
        c1.metric("Hold (days)", cp.get("expected_holding_period_days", "—"))
        c2.metric("Cadence", cp.get("monitoring_cadence", "—").upper())
        cat_safe = _html.escape(str(cp.get("resolution_catalyst", "—")))
        st.markdown(
            f"<div style='color:#555570;font-size:11px;margin-top:6px;'>CATALYST: </div>"
            f"<div style='color:#e8e8e8;font-size:13px;'>{cat_safe}</div>",
            unsafe_allow_html=True,
        )
        _render_challenge_chat("Catalyst Path", cp, f"{idea_idx}_catalyst_path")

    # ── 9. Priors / Posteriors ──────────────────────────────────────────────
    priors = trace.get("priors", {})
    prior = priors.get("prior_probability_win", 0)
    posterior = priors.get("posterior_after_evidence", 0)
    info_val = priors.get("information_value", round(posterior - prior, 4))
    info_color = "#00d4aa" if info_val >= 0 else "#ff4757"
    with st.expander(f"🎲 Priors → Posterior — {prior:.0%} → {posterior:.0%} (Δ {info_val:+.0%})"):
        c1, c2, c3 = st.columns(3)
        c1.metric("Prior P(win)", f"{prior:.1%}")
        c2.metric("Posterior P(win)", f"{posterior:.1%}")
        c3.metric(
            "Information Value",
            f"{info_val:+.1%}",
            delta=f"{info_val:+.1%}",
            delta_color="normal",
        )
        if abs(info_val) > 0.20:
            st.warning(f"ΔP = {info_val:+.0%} > 20% — high information value; defend this update.")
        _render_challenge_chat("Priors / Posterior", priors, f"{idea_idx}_priors")


def _check_and_show_kill_criteria_alerts(journal_df: pd.DataFrame, macro: dict):
    """Check unfired kill criteria for open trades and show ⚠️ banners when they fire."""
    if journal_df.empty:
        return
    open_trades = journal_df[journal_df["status"] == "open"].to_dict("records")
    if not open_trades:
        return

    for trade in open_trades:
        trade_id = trade.get("id")
        if not trade_id:
            continue
        kc_df = db.get_kill_criteria(trade_id)
        if kc_df.empty:
            continue
        unfired = kc_df[kc_df["fired_at"].isna()]
        for _, row in unfired.iterrows():
            criterion = row["criterion_text"]
            fires = criterion_fires(criterion, macro)
            if fires is True:
                fired_val = f"VIX={macro.get('VIX', '?'):.1f}" if "VIX" in criterion.upper() else "triggered"
                db.fire_kill_criterion(int(row["id"]), fired_val)
                pl = trade.get("actual_pl")
                pl_str = f"+{pl:.1f}%" if (pl and pl > 0) else (f"{pl:.1f}%" if pl else "open")
                crit_safe = _html.escape(criterion)
                ticker_safe = _html.escape(str(trade.get("ticker", "?")))
                direction_safe = _html.escape(str(trade.get("direction", "?")))
                entry_val = trade.get("entry", 0) or 0
                st.markdown(
                    f"<div style='background:#1a0a0a;border:2px solid #ff4757;border-radius:8px;"
                    f"padding:14px 16px;margin-bottom:12px;'>"
                    f"<div style='color:#ff4757;font-weight:bold;font-family:monospace;margin-bottom:6px;'>"
                    f"⚠️ THESIS INVALIDATED — review position</div>"
                    f"<div style='color:#e8e8e8;font-size:13px;margin-bottom:4px;'>"
                    f"Trade: {ticker_safe} {direction_safe} @ ${entry_val:.2f}</div>"
                    f"<div style='color:#ffa502;font-size:12px;margin-bottom:4px;'>"
                    f"Kill criterion fired: \"{crit_safe}\"</div>"
                    f"<div style='color:#555570;font-size:12px;'>Current P&amp;L: {pl_str}</div></div>",
                    unsafe_allow_html=True,
                )
                # Action buttons
                col_rev, col_ign, _ = st.columns([1, 1, 3])
                with col_rev:
                    if st.button("📋 Review", key=f"kc_review_{row['id']}"):
                        st.info("Navigate to Alpha Lab → Post-Mortem to review this trade.")
                with col_ign:
                    ignore_key = f"kc_ignore_{row['id']}"
                    if st.button("🙈 Ignore (log reason)", key=ignore_key):
                        st.session_state[f"kc_ignore_open_{row['id']}"] = True
                if st.session_state.get(f"kc_ignore_open_{row['id']}", False):
                    with st.form(key=f"kc_ignore_form_{row['id']}"):
                        reason = st.text_input("Reason for ignoring this kill criterion:")
                        if st.form_submit_button("Log"):
                            db.add_hypothesis(
                                hypothesis_text=f"[KILL-IGNORED] {trade.get('ticker','')} — {criterion}: {reason}",
                                trade_id=trade_id,
                                priority=3,
                            )
                            st.session_state[f"kc_ignore_open_{row['id']}"] = False
                            st.success("Logged to Research Queue")
                            st.rerun()


def render(fg_score: float = 50.0):
    st.markdown("### 💡 Trade Idea Engine")

    macro = fetch_macro_data()
    vix = macro.get("VIX", 18)
    regime_info = detect_regime(vix, macro.get("spread_10_2", 0), fg_score)
    regime = regime_info["regime"]

    positions = db.get_positions()
    portfolio_df = fetch_portfolio_data(positions) if not positions.empty else None

    # Regime context bar
    st.markdown(
        f"""<div style='background:#12121a;border:1px solid {regime_info["color"]};
        border-radius:6px;padding:10px 16px;margin-bottom:16px;'>
        <span style='color:#555570;font-size:11px;'>CURRENT REGIME</span>&nbsp;&nbsp;
        <span style='color:{regime_info["color"]};font-weight:bold;font-family:monospace;'>{regime}</span>
        &nbsp;&nbsp;<span style='color:#555570;font-size:12px;'>{regime_info["description"]}</span>
        </div>""",
        unsafe_allow_html=True,
    )

    # Kill criteria checks for open trades
    journal_df = db.get_trade_journal()
    _check_and_show_kill_criteria_alerts(journal_df, macro)

    col1, col2 = st.columns([3, 1])
    with col2:
        if st.button("🔄 Generate New Ideas", use_container_width=True):
            from engine import ai_engine as _ae
            cache_key = f"trade_ideas_{regime}_{fg_score:.0f}"
            _ae._ai_cache.pop(cache_key, None)
            _ae._ai_cache_ttl.pop(cache_key, None)
            st.rerun()

    with st.spinner("AI generating trade ideas with reasoning traces..."):
        ideas = generate_trade_ideas(portfolio_df, macro, fg_score)

    if not ideas:
        st.info("No ideas available. Configure ANTHROPIC_API_KEY for AI-powered trade ideas.")
        return

    # Check earnings calendar
    earnings = {e["ticker"]: e["date"] for e in fetch_earnings_calendar()}

    for i, idea in enumerate(ideas):
        ticker = idea.get("ticker", "?")
        direction = idea.get("direction", "LONG").upper()
        conf_str = idea.get("confidence", "🟡 MEDIUM")
        entry = idea.get("entry", 0)
        target = idea.get("target", 0)
        stop = idea.get("stop", 0)
        rr = abs(target - entry) / abs(entry - stop) if abs(entry - stop) > 0 else 0
        conf_color = _confidence_color(conf_str)
        dir_color = _direction_color(direction)
        trace = idea.get("reasoning_trace", {})

        calendar_note = ""
        if ticker in earnings:
            calendar_note = f"⚠️ Earnings: {earnings[ticker]} — consider sizing down pre-event"

        reasoning_safe = _html.escape(idea.get("reasoning", ""))
        sizing_safe    = _html.escape(idea.get("sizing", "—"))
        risk_safe      = _html.escape(idea.get("risk", "—"))
        timeframe_safe = _html.escape(idea.get("timeframe", "—"))
        cal_safe       = _html.escape(calendar_note)

        calendar_html = (
            f'<div style="color:#ffa502;font-size:12px;margin-top:8px;">{cal_safe}</div>'
            if cal_safe else ""
        )

        # Confidence downgrade badge
        downgrade_badge = ""
        if trace.get("confidence_downgrade"):
            downgrade_badge = (
                "<span style='background:#ff4757;color:#fff;padding:2px 8px;border-radius:4px;"
                "font-size:11px;margin-left:6px;'>⬇️ DOWNGRADED</span>"
            )

        st.markdown(
            f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
            padding:16px;margin-bottom:8px;'>
            <div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;'>
              <div>
                <span style='color:{dir_color};font-family:monospace;font-size:20px;font-weight:bold;'>
                  {ticker}</span>
                <span style='background:{dir_color};color:#0a0a0f;padding:3px 10px;border-radius:4px;
                  font-size:12px;font-weight:bold;margin-left:10px;'>{direction}</span>
                <span style='background:#1e1e2e;color:{conf_color};padding:3px 10px;border-radius:4px;
                  font-size:12px;margin-left:6px;'>{conf_str}</span>{downgrade_badge}
                <span style='color:#555570;font-size:12px;margin-left:10px;'>
                  {idea.get("type","equity").upper()} · {timeframe_safe}</span>
              </div>
              <div style='text-align:right;'>
                <span style='color:#555570;font-size:11px;'>R:R</span>
                <span style='color:#e8e8e8;font-family:monospace;font-size:16px;margin-left:6px;'>
                  {rr:.1f}x</span>
              </div>
            </div>
            <div style='display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:12px;'>
              <div style='background:#0a0a0f;border-radius:6px;padding:10px;text-align:center;'>
                <div style='color:#555570;font-size:11px;'>ENTRY</div>
                <div style='color:#e8e8e8;font-family:monospace;font-size:16px;font-weight:bold;'>
                  ${entry:.2f}</div>
              </div>
              <div style='background:#0a0a0f;border-radius:6px;padding:10px;text-align:center;'>
                <div style='color:#555570;font-size:11px;'>TARGET</div>
                <div style='color:#00d4aa;font-family:monospace;font-size:16px;font-weight:bold;'>
                  ${target:.2f}</div>
              </div>
              <div style='background:#0a0a0f;border-radius:6px;padding:10px;text-align:center;'>
                <div style='color:#555570;font-size:11px;'>STOP</div>
                <div style='color:#ff4757;font-family:monospace;font-size:16px;font-weight:bold;'>
                  ${stop:.2f}</div>
              </div>
            </div>
            <div style='color:#e8e8e8;font-size:13px;line-height:1.6;margin-bottom:10px;'>
              {reasoning_safe}</div>
            <div style='display:flex;justify-content:space-between;align-items:center;
              border-top:1px solid #1e1e2e;padding-top:10px;'>
              <div>
                <span style='color:#555570;font-size:11px;'>SIZING: </span>
                <span style='color:#ffa502;font-size:12px;'>{sizing_safe}</span>
              </div>
              <div>
                <span style='color:#555570;font-size:11px;'>RISK: </span>
                <span style='color:#ff4757;font-size:12px;'>{risk_safe}</span>
              </div>
            </div>
            {calendar_html}</div>""",
            unsafe_allow_html=True,
        )

        # Reasoning trace tree
        if trace:
            _render_trace_tree(trace, i)

        # Action buttons
        col_a, col_b, _ = st.columns([1, 1, 3])
        with col_a:
            if st.button(f"📝 Log to Journal", key=f"log_{i}_{ticker}"):
                # Extract priors for DB columns
                priors = trace.get("priors", {}) if trace else {}
                prior_p = priors.get("prior_probability_win")
                posterior_p = priors.get("posterior_after_evidence")
                trace_json = json.dumps(trace) if trace else None

                trade_id = db.add_trade(
                    ticker=ticker,
                    direction=direction,
                    entry=entry,
                    target=target,
                    stop=stop,
                    reasoning=idea.get("reasoning", ""),
                    regime=regime,
                    confidence=conf_str.replace("🟢 ", "").replace("🟡 ", "").replace("🔴 ", ""),
                    source="ai_engine",
                    reasoning_trace_json=trace_json,
                    prior_probability=prior_p,
                    posterior_probability=posterior_p,
                )

                # Log kill criteria
                kill_criteria = trace.get("kill_criteria", []) if trace else []
                for criterion in kill_criteria:
                    db.add_kill_criterion(trade_id, criterion)

                st.success(
                    f"✅ {ticker} logged to trade journal"
                    + (f" with {len(kill_criteria)} kill criteria" if kill_criteria else "")
                )
        with col_b:
            if st.button(f"🔬 Create Hypothesis", key=f"hyp_{i}_{ticker}"):
                db.add_hypothesis(
                    hypothesis_text=f"{ticker} {direction} — {idea.get('reasoning','')[:100]}",
                    original_trade_idea=f"{direction} {ticker} @ ${entry}",
                    original_reasoning=idea.get("reasoning", ""),
                    test_description=f"Track {ticker} {direction} from ${entry} to ${target} with stop ${stop}",
                    priority=2 if "MEDIUM" in conf_str else 3,
                )
                st.success(f"✅ Hypothesis created in Alpha Lab")

        st.markdown("<hr style='border-color:#1e1e2e;margin:8px 0 16px;'>", unsafe_allow_html=True)

    # Sizing rules reminder
    st.markdown(
        """<div style='background:#0a0a0f;border:1px solid #1e1e2e;border-radius:6px;padding:12px 16px;'>
        <span style='color:#555570;font-size:11px;font-weight:bold;'>POSITION SIZING RULES</span><br>
        <span style='color:#555570;font-size:12px;'>
        Max single-name: 20% · Options risk: 2% max · Futures: 1% max<br>
        🟢 HIGH = full size · 🟡 MEDIUM = 2/3 size · 🔴 UNVALIDATED = 1/3 size
        </span>
        </div>""",
        unsafe_allow_html=True,
    )
