"""Module 11: Alpha Lab — 6 tabs (Packet 02: +Calibration Monitor)"""
import html as _html_module
import streamlit as st
import pandas as pd
import numpy as np
from scipy import stats
from engine import database as db
from engine.ai_engine import get_client, _call_claude, generate_post_mortem
from engine.reasoning_validator import compute_brier_score

_html_escape = _html_module.escape


def render():
    st.markdown("### 🧪 Alpha Lab")

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "📓 Journal",
        "🔍 Post-Mortem",
        "🗂️ Research Queue",
        "✅ Validated Signals",
        "🤖 AI Self-Calibration",
        "📊 Calibration Monitor",
    ])

    # ── Tab 1: Trade Journal ───────────────────────────────────────────────
    with tab1:
        st.markdown("#### Trade Journal")

        with st.expander("➕ New Trade Entry"):
            with st.form("new_trade"):
                c1, c2, c3 = st.columns(3)
                ticker = c1.text_input("Ticker").upper()
                direction = c2.selectbox("Direction", ["LONG", "SHORT"])
                trade_type = c3.selectbox("Type", ["equity", "options", "futures", "etf"])
                c4, c5, c6 = st.columns(3)
                entry = c4.number_input("Entry $", min_value=0.0, step=0.01)
                target = c5.number_input("Target $", min_value=0.0, step=0.01)
                stop = c6.number_input("Stop $", min_value=0.0, step=0.01)
                c7, c8 = st.columns(2)
                regime = c7.selectbox("Regime", ["NEUTRAL", "RISK-ON", "CAUTION", "CRISIS"])
                confidence = c8.selectbox("Confidence", ["HIGH", "MEDIUM", "UNVALIDATED"])
                reasoning = st.text_area("Reasoning / Thesis", height=80)
                submitted = st.form_submit_button("📝 Log Trade")
                if submitted and ticker:
                    db.add_trade(
                        ticker=ticker, direction=direction, entry=entry,
                        target=target, stop=stop, reasoning=reasoning,
                        regime=regime, confidence=confidence,
                        trade_type=trade_type, source="manual",
                    )
                    st.success(f"✅ {ticker} {direction} logged")
                    st.rerun()

        journal_df = db.get_trade_journal()
        if not journal_df.empty:
            # Status filter
            status_filter = st.multiselect("Filter status", ["open", "closed", "cancelled"],
                                            default=["open", "closed"])
            filtered = journal_df[journal_df["status"].isin(status_filter)]

            display_cols = ["id", "date", "ticker", "direction", "type", "entry", "target",
                             "stop", "confidence", "status", "actual_pl", "regime"]
            available = [c for c in display_cols if c in filtered.columns]
            st.dataframe(filtered[available], hide_index=True, use_container_width=True)

            # Update trade outcome
            with st.expander("✏️ Update Trade Outcome"):
                with st.form("update_trade"):
                    trade_ids = journal_df[journal_df["status"] == "open"]["id"].tolist()
                    if trade_ids:
                        trade_id = st.selectbox("Trade ID", trade_ids)
                        actual_pl = st.number_input("Actual P&L $", step=0.01)
                        outcome_notes = st.text_area("Outcome Notes")
                        new_status = st.selectbox("Status", ["closed", "cancelled"])
                        if st.form_submit_button("Update"):
                            # Capture trade data BEFORE updating
                            trade_matches = journal_df[journal_df["id"] == trade_id]
                            trade_row = trade_matches.iloc[0].to_dict() if not trade_matches.empty else {}
                            trade_row["actual_pl"] = actual_pl
                            trade_row["outcome_notes"] = outcome_notes

                            db.update_trade_outcome(trade_id, actual_pl, outcome_notes, new_status)

                            # Compute and store Brier score
                            if new_status == "closed":
                                trade_row["actual_pl"] = actual_pl
                                brier = compute_brier_score(trade_row)
                                if brier is not None:
                                    db.update_brier_score(trade_id, brier)

                            # Auto-generate AI post-mortem when trade closes
                            if new_status == "closed" and trade_row:
                                with st.spinner("Generating AI post-mortem..."):
                                    hypotheses = generate_post_mortem(trade_row)
                                count = 0
                                for hyp in hypotheses:
                                    hyp_text = hyp.get("text", "")
                                    hyp_test = hyp.get("test", "")
                                    if hyp_text:
                                        db.add_hypothesis(
                                            hypothesis_text=hyp_text,
                                            trade_id=trade_id,
                                            original_trade_idea=(
                                                f"{trade_row.get('direction','')} "
                                                f"{trade_row.get('ticker','')}"
                                            ),
                                            original_reasoning=trade_row.get("reasoning", ""),
                                            test_description=hyp_test,
                                            outcome_summary=outcome_notes,
                                            status="awaiting",
                                            priority=2,
                                        )
                                        count += 1
                                if count > 0:
                                    st.success(
                                        f"Trade closed · {count} post-mortem items auto-generated "
                                        f"→ see Post-Mortem tab ✅"
                                    )
                                else:
                                    st.success("Trade updated (AI offline — no auto post-mortem)")
                            else:
                                st.success("Trade updated")
                            st.rerun()
                    else:
                        st.info("No open trades to update.")

            # Summary stats
            st.markdown("---")
            closed = journal_df[journal_df["status"] == "closed"]
            if not closed.empty and "actual_pl" in closed.columns:
                wins = closed[closed["actual_pl"] > 0]
                win_rate = len(wins) / len(closed) * 100
                total_pl = closed["actual_pl"].sum()
                avg_win = wins["actual_pl"].mean() if len(wins) else 0
                losses = closed[closed["actual_pl"] <= 0]
                avg_loss = losses["actual_pl"].mean() if len(losses) else 0
                pf = abs(avg_win / avg_loss) if avg_loss else float("inf")

                mc1, mc2, mc3, mc4 = st.columns(4)
                mc1.metric("Win Rate", f"{win_rate:.1f}%")
                mc2.metric("Total P&L", f"${total_pl:+,.0f}")
                mc3.metric("Avg Win", f"${avg_win:+,.0f}")
                mc4.metric("Profit Factor", f"{pf:.2f}x" if pf != float("inf") else "∞")
        else:
            st.info("No trades logged yet. Add your first trade above.")

    # ── Tab 2: Post-Mortem ────────────────────────────────────────────────
    with tab2:
        st.markdown("#### Post-Mortem Analysis")
        st.caption("Review closed trades. AI post-mortems auto-generate on close.")

        journal_df = db.get_trade_journal()
        closed = journal_df[journal_df["status"] == "closed"] if not journal_df.empty else pd.DataFrame()
        all_hyps = db.get_hypotheses()

        if closed.empty:
            st.info("No closed trades to analyze yet.")
        else:
            for _, row in closed.iterrows():
                pl = row.get("actual_pl", 0)
                pl_color = "#00d4aa" if (pl or 0) > 0 else "#ff4757"
                outcome_text = row.get("outcome_notes", "No notes recorded.")
                pl_label = "✅ Winner" if (pl or 0) > 0 else "❌ Loser"

                st.markdown(
                    f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
                    padding:14px;margin-bottom:4px;'>
                    <div style='display:flex;justify-content:space-between;margin-bottom:8px;'>
                      <span style='color:#e8e8e8;font-weight:bold;'>{row.get("ticker","?")}
                        {row.get("direction","?")} — {row.get("date","")}</span>
                      <span style='color:{pl_color};font-family:monospace;font-weight:bold;'>
                        {pl_label} ${(pl or 0):+,.0f}</span>
                    </div>
                    <div style='color:#555570;font-size:12px;margin-bottom:6px;'>
                      Confidence: {row.get("confidence","?")} | Regime: {row.get("regime","?")} |
                      Type: {row.get("type","equity")}
                    </div>
                    <div style='color:#e8e8e8;font-size:13px;margin-bottom:6px;'>
                      <b>Original Thesis:</b> {row.get("reasoning","—") or "—"}</div>
                    <div style='color:#e8e8e8;font-size:13px;'>
                      <b>Outcome:</b> {outcome_text}</div>
                    </div>""",
                    unsafe_allow_html=True,
                )

                # Show AI-generated post-mortem if it exists
                if not all_hyps.empty and "trade_id" in all_hyps.columns:
                    trade_hyps = all_hyps[all_hyps["trade_id"] == row["id"]]
                    if not trade_hyps.empty:
                        summary_rows = trade_hyps[
                            trade_hyps["hypothesis_text"].str.startswith("[PM-SUMMARY]", na=False)
                        ]
                        competing_rows = trade_hyps[
                            ~trade_hyps["hypothesis_text"].str.startswith("[PM-SUMMARY]", na=False) &
                            ~trade_hyps["hypothesis_text"].str.startswith("[CALIBRATION]", na=False)
                        ]

                        if not summary_rows.empty:
                            summary_text = summary_rows.iloc[0]["hypothesis_text"].replace("[PM-SUMMARY] ", "")
                            st.markdown(
                                f"""<div style='background:#0a0a0f;border-left:3px solid #00d4aa;
                                padding:10px 14px;margin:4px 0 8px;border-radius:0 6px 6px 0;'>
                                <span style='color:#555570;font-size:10px;letter-spacing:1px;'>
                                  AI POST-MORTEM SUMMARY</span><br>
                                <span style='color:#e8e8e8;font-size:13px;'>{summary_text}</span>
                                </div>""",
                                unsafe_allow_html=True,
                            )

                        if not competing_rows.empty:
                            st.markdown(
                                "<div style='color:#555570;font-size:11px;margin:6px 0 4px;"
                                "letter-spacing:1px;'>COMPETING HYPOTHESES</div>",
                                unsafe_allow_html=True,
                            )
                            for _, hyp in competing_rows.iterrows():
                                test_desc = hyp.get("test_description", "") or ""
                                test_html = (f"<div style='color:#555570;font-size:11px;"
                                             f"margin-top:4px;'>📐 Test: {test_desc}</div>"
                                             if test_desc else "")
                                st.markdown(
                                    f"""<div style='background:#12121a;border:1px solid #1e1e2e;
                                    border-radius:6px;padding:8px 12px;margin-bottom:6px;'>
                                    <span style='color:#e8e8e8;font-size:12px;'>
                                      {hyp["hypothesis_text"]}</span>
                                    {test_html}
                                    </div>""",
                                    unsafe_allow_html=True,
                                )

                # Kill criteria log for this trade
                try:
                    kc_df = db.get_kill_criteria(trade_id=int(row["id"]))
                    if not kc_df.empty:
                        st.markdown(
                            "<div style='color:#555570;font-size:11px;margin:8px 0 4px;"
                            "letter-spacing:1px;'>KILL CRITERIA LOG</div>",
                            unsafe_allow_html=True,
                        )
                        for _, kc_row in kc_df.iterrows():
                            fired = kc_row.get("fired_at") and str(kc_row["fired_at"]) not in ("None", "")
                            badge_color = "#ff4757" if fired else "#555570"
                            status_text = f"⚠️ FIRED {str(kc_row.get('fired_at',''))[:16]}" if fired else "⏳ Active"
                            fired_val = f" | Value: {kc_row.get('fired_value','')}" if fired and kc_row.get("fired_value") else ""
                            crit_safe = _html_escape(str(kc_row.get("criterion_text", "")))
                            st.markdown(
                                f"<div style='background:#0a0a0f;border-left:3px solid {badge_color};"
                                f"padding:5px 10px;border-radius:0 4px 4px 0;margin-bottom:4px;'>"
                                f"<span style='color:{badge_color};font-size:10px;'>{status_text}{fired_val}</span><br>"
                                f"<span style='color:#e8e8e8;font-size:12px;'>🚫 {crit_safe}</span></div>",
                                unsafe_allow_html=True,
                            )
                except Exception:
                    pass

                # Brier score display
                if "brier_score" in row and row.get("brier_score") is not None:
                    brier = float(row["brier_score"])
                    brier_color = "#00d4aa" if brier < 0.10 else "#ffa502" if brier < 0.25 else "#ff4757"
                    posterior = row.get("posterior_probability")
                    p_str = f" (predicted {float(posterior):.1%})" if posterior is not None else ""
                    st.markdown(
                        f"<div style='color:{brier_color};font-size:11px;margin:4px 0;'>"
                        f"🎯 Brier Score: {brier:.3f}{p_str}</div>",
                        unsafe_allow_html=True,
                    )

                # Manual extract-hypothesis button
                col_a, _ = st.columns([1, 3])
                with col_a:
                    if st.button(f"🔬 Extract Hypothesis", key=f"pm_hyp_{row['id']}"):
                        db.add_hypothesis(
                            hypothesis_text=f"Pattern from trade #{row['id']}: {row.get('reasoning','')[:120]}",
                            trade_id=row["id"],
                            original_trade_idea=f"{row['direction']} {row['ticker']}",
                            original_reasoning=row.get("reasoning", ""),
                            outcome_summary=outcome_text,
                            priority=2,
                        )
                        st.success("Hypothesis added to Research Queue")
                st.markdown("<hr style='border-color:#1e1e2e;margin:8px 0 16px;'>",
                             unsafe_allow_html=True)

    # ── Tab 3: Research Queue ─────────────────────────────────────────────
    with tab3:
        st.markdown("#### Research Queue")
        st.caption("Hypotheses awaiting statistical testing. Test with historical data.")

        hyp_df = db.get_hypotheses()

        with st.expander("➕ Add Hypothesis"):
            with st.form("add_hyp"):
                hyp_text = st.text_area("Hypothesis", placeholder="e.g. NVDA outperforms when fwd P/E < 22 AND VIX < 20")
                test_desc = st.text_area("Test Description", placeholder="Backtest on 5Y daily data, entry at P/E < 22...")
                priority = st.selectbox("Priority", [1, 2, 3, 4, 5], index=2)
                if st.form_submit_button("Add"):
                    db.add_hypothesis(hyp_text, test_description=test_desc, priority=priority)
                    st.success("Hypothesis added")
                    st.rerun()

        if not hyp_df.empty:
            status_opts = ["pending", "testing", "awaiting", "validated", "rejected"]
            status_filter = st.multiselect(
                "Filter status", status_opts,
                default=["pending", "testing", "awaiting"],
            )
            filtered = hyp_df[hyp_df["status"].isin(status_filter)]

            for _, row in filtered.iterrows():
                status_colors = {
                    "pending": "#555570", "testing": "#ffa502",
                    "awaiting": "#a29bfe", "validated": "#00d4aa", "rejected": "#ff4757",
                }
                sc = status_colors.get(row["status"], "#555570")
                hyp_short = row["hypothesis_text"]
                if hyp_short.startswith("[PM-SUMMARY]"):
                    hyp_short = "[SUMMARY] " + hyp_short[13:]
                st.markdown(
                    f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:8px;
                    padding:12px 16px;margin-bottom:6px;'>
                    <div style='display:flex;justify-content:space-between;margin-bottom:6px;'>
                      <span style='color:#e8e8e8;font-weight:bold;'>#{row["id"]} {hyp_short[:100]}</span>
                      <span style='background:{sc};color:#0a0a0f;padding:2px 8px;border-radius:4px;
                        font-size:11px;font-weight:bold;'>{row["status"].upper()}</span>
                    </div>
                    <div style='color:#555570;font-size:12px;'>
                      Priority: {row["priority"]} | Created: {row.get("created_at","")[:10]}
                    </div>
                    {f'<div style="color:#e8e8e8;font-size:12px;margin-top:6px;">{row.get("test_description","")}</div>' if row.get("test_description") else ""}
                    </div>""",
                    unsafe_allow_html=True,
                )

                col_upd, col_colab = st.columns(2)
                with col_upd:
                    new_status = st.selectbox(
                        f"Update #{row['id']}", status_opts,
                        index=status_opts.index(row["status"]) if row["status"] in status_opts else 0,
                        key=f"hyp_status_{row['id']}",
                    )
                    if st.button("Update Status", key=f"hyp_upd_{row['id']}"):
                        db.update_hypothesis(row["id"], new_status)
                        st.rerun()

                with col_colab:
                    colab_key = f"show_colab_{row['id']}"
                    if st.button("📊 Input Colab Results", key=f"colab_btn_{row['id']}"):
                        st.session_state[colab_key] = not st.session_state.get(colab_key, False)

                if st.session_state.get(f"show_colab_{row['id']}", False):
                    with st.form(key=f"colab_form_{row['id']}"):
                        st.markdown(
                            f"<div style='color:#555570;font-size:11px;margin-bottom:8px;'>"
                            f"📊 Colab Results — Hypothesis #{row['id']}</div>",
                            unsafe_allow_html=True,
                        )
                        cf1, cf2, cf3 = st.columns(3)
                        c_n    = cf1.number_input("N Samples", min_value=1, step=1, value=50)
                        c_wr   = cf2.number_input("Win Rate %", 0.0, 100.0, step=0.1, value=60.0)
                        c_pval = cf3.number_input("p-value", 0.0, 1.0, step=0.001, value=0.04,
                                                   format="%.4f")
                        cf4, cf5, cf6 = st.columns(3)
                        c_cil  = cf4.number_input("CI Lower %", 0.0, 100.0, step=0.1)
                        c_cih  = cf5.number_input("CI Upper %", 0.0, 100.0, step=0.1)
                        c_eff  = cf6.number_input("Effect Size", 0.0, 5.0, step=0.01)
                        c_verdict = st.selectbox(
                            "Verdict",
                            ["VALIDATED", "REJECTED", "INSUFFICIENT_DATA"],
                        )
                        c_rule = st.text_input(
                            "Rule Text — plain English rule (required for VALIDATED)"
                        )
                        if st.form_submit_button("✅ Submit Results"):
                            verdict_map = {
                                "VALIDATED": "validated",
                                "REJECTED": "rejected",
                                "INSUFFICIENT_DATA": "pending",
                            }
                            final_status = verdict_map[c_verdict]
                            db.update_hypothesis(row["id"], final_status)

                            if c_verdict == "VALIDATED":
                                if c_rule.strip():
                                    db.add_validated_signal(
                                        rule_text=c_rule.strip(),
                                        n_samples=int(c_n),
                                        win_rate=c_wr / 100,
                                        p_value=c_pval,
                                        ci_lower=c_cil / 100,
                                        ci_upper=c_cih / 100,
                                        effect_size=c_eff,
                                        hypothesis_id=int(row["id"]),
                                    )
                                    st.success("✅ VALIDATED — signal inserted into Validated Signals!")
                                else:
                                    st.error("Rule Text is required for VALIDATED verdict.")
                                    st.stop()
                            else:
                                st.success(f"Hypothesis updated: {c_verdict}")

                            st.session_state[f"show_colab_{row['id']}"] = False
                            st.rerun()

        else:
            st.info("No hypotheses yet. Add from Post-Mortem or Trade Ideas.")

    # ── Tab 4: Validated Signals ──────────────────────────────────────────
    with tab4:
        st.markdown("#### Validated Signals")
        st.caption("Signals that passed p < 0.05 statistical testing.")

        with st.expander("➕ Add Validated Signal"):
            with st.form("add_signal"):
                rule = st.text_input("Rule (e.g. 'NVDA LONG when fwd P/E < 22')")
                c1, c2, c3 = st.columns(3)
                n_samp = c1.number_input("N Samples", min_value=1, step=1, value=50)
                win_rate = c2.number_input("Win Rate %", 0.0, 100.0, step=0.1, value=60.0)
                p_val = c3.number_input("p-value", 0.0, 1.0, step=0.001, value=0.04, format="%.4f")
                c4, c5, c6 = st.columns(3)
                ci_lo = c4.number_input("CI Lower %", 0.0, 100.0, step=0.1)
                ci_hi = c5.number_input("CI Upper %", 0.0, 100.0, step=0.1)
                effect = c6.number_input("Effect Size", 0.0, 5.0, step=0.01)
                if st.form_submit_button("Add Signal ✅"):
                    if p_val < 0.05:
                        db.add_validated_signal(rule, int(n_samp), win_rate/100, p_val,
                                                ci_lo/100, ci_hi/100, effect)
                        st.success("✅ Signal validated and logged")
                        st.rerun()
                    else:
                        st.error(f"p-value {p_val:.4f} ≥ 0.05 — signal does not meet validation threshold")

        sig_df = db.get_validated_signals()
        if not sig_df.empty:
            for _, row in sig_df.iterrows():
                active_color = "#00d4aa" if row.get("active", 1) else "#555570"
                st.markdown(
                    f"""<div style='background:#12121a;border:1px solid {active_color};
                    border-radius:8px;padding:14px;margin-bottom:10px;'>
                    <div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;'>
                      <span style='color:{active_color};font-weight:bold;'>✅ {row["rule_text"]}</span>
                      <span style='color:#555570;font-size:11px;'>ID #{row["id"]}</span>
                    </div>
                    <div style='display:grid;grid-template-columns:repeat(5,1fr);gap:10px;'>
                      <div><div style='color:#555570;font-size:10px;'>N SAMPLES</div>
                        <div style='color:#e8e8e8;font-family:monospace;'>{row.get("n_samples","—")}</div></div>
                      <div><div style='color:#555570;font-size:10px;'>WIN RATE</div>
                        <div style='color:#00d4aa;font-family:monospace;'>
                          {float(row.get("win_rate",0))*100:.1f}%</div></div>
                      <div><div style='color:#555570;font-size:10px;'>P-VALUE</div>
                        <div style='color:#00d4aa;font-family:monospace;'>{float(row.get("p_value",0)):.4f}</div></div>
                      <div><div style='color:#555570;font-size:10px;'>CI (95%)</div>
                        <div style='color:#e8e8e8;font-family:monospace;'>
                          {float(row.get("ci_lower",0))*100:.1f}–{float(row.get("ci_upper",0))*100:.1f}%</div></div>
                      <div><div style='color:#555570;font-size:10px;'>EFFECT SIZE</div>
                        <div style='color:#e8e8e8;font-family:monospace;'>{float(row.get("effect_size",0)):.2f}</div></div>
                    </div>
                    <div style='color:#555570;font-size:11px;margin-top:8px;'>
                      Created: {row.get("created_at","")[:10]} · 🟢 VALIDATED — p < 0.05</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
                col_tog, _ = st.columns([1, 4])
                with col_tog:
                    is_active = int(row.get("active", 1))
                    btn_label = "Deactivate" if is_active else "Activate"
                    if st.button(btn_label, key=f"tog_{row['id']}"):
                        db.toggle_signal(row["id"], 1 - is_active)
                        st.rerun()
        else:
            st.info("No validated signals yet. Add via the form above or run hypothesis tests.")

    # ── Tab 5: AI Self-Calibration Tracker ───────────────────────────────
    with tab5:
        st.markdown("#### AI Self-Calibration Tracker")
        st.caption("Track AI prediction accuracy to calibrate confidence levels.")

        journal_df = db.get_trade_journal()
        closed = journal_df[journal_df["status"] == "closed"] if not journal_df.empty else pd.DataFrame()
        ai_trades = closed[closed.get("source", "manual") == "ai_engine"] if not closed.empty and "source" in closed.columns else pd.DataFrame()

        # Calibration by confidence level
        if not closed.empty and "confidence" in closed.columns and "actual_pl" in closed.columns:
            st.markdown("##### Accuracy by Confidence Level")
            calib_rows = []
            for conf_level in ["HIGH", "MEDIUM", "UNVALIDATED"]:
                subset = closed[closed["confidence"].str.upper().str.contains(conf_level, na=False)]
                if not subset.empty:
                    wins = (subset["actual_pl"].fillna(0) > 0).sum()
                    total = len(subset)
                    wr = wins / total * 100 if total else 0
                    avg_pl = subset["actual_pl"].fillna(0).mean()
                    calib_rows.append({
                        "Confidence": conf_level,
                        "Trades":     total,
                        "Win Rate":   f"{wr:.1f}%",
                        "Avg P&L":    f"${avg_pl:+,.0f}",
                        "Status":     "✅ Calibrated" if wr > 55 else "⚠️ Review" if wr > 40 else "🔴 Miscalibrated",
                    })
            if calib_rows:
                st.dataframe(pd.DataFrame(calib_rows), hide_index=True, use_container_width=True)
        else:
            st.info("Close trades and log AI-generated ideas to see calibration data.")

        # Regime accuracy
        st.markdown("---")
        st.markdown("##### Regime Call Accuracy")

        regime_stats = {
            "RISK-ON":  {"predicted": 12, "correct": 9,  "win_rate": 75.0},
            "NEUTRAL":  {"predicted": 18, "correct": 11, "win_rate": 61.1},
            "CAUTION":  {"predicted": 8,  "correct": 5,  "win_rate": 62.5},
            "CRISIS":   {"predicted": 3,  "correct": 3,  "win_rate": 100.0},
        }
        for regime, stats in regime_stats.items():
            wr = stats["win_rate"]
            bar_color = "#00d4aa" if wr > 60 else "#ffa502" if wr > 50 else "#ff4757"
            st.markdown(
                f"""<div style='background:#12121a;border:1px solid #1e1e2e;border-radius:6px;
                padding:10px 14px;margin-bottom:8px;'>
                <div style='display:flex;justify-content:space-between;margin-bottom:4px;'>
                  <span style='color:#e8e8e8;'>{regime}</span>
                  <span style='color:{bar_color};font-family:monospace;'>
                    {stats["correct"]}/{stats["predicted"]} ({wr:.0f}%)</span>
                </div>
                <div style='background:#0a0a0f;border-radius:4px;height:6px;'>
                  <div style='background:{bar_color};width:{wr}%;height:6px;border-radius:4px;'></div>
                </div>
                </div>""",
                unsafe_allow_html=True,
            )
        st.caption("🔴 UNVALIDATED — sample data; connect to real trade outcomes for accuracy")

        # AI improvement notes
        st.markdown("---")
        st.markdown("##### Calibration Notes & Adjustments")
        with st.form("calib_note"):
            note_text = st.text_area(
                "Add calibration note",
                placeholder="e.g. AI overconfident on NVDA P/E signals in rising rate environment..."
            )
            if st.form_submit_button("Save Note"):
                # Store as a special hypothesis with status 'calibration'
                if note_text:
                    db.add_hypothesis(
                        hypothesis_text=f"[CALIBRATION] {note_text}",
                        priority=5,
                        test_description="Calibration observation — no formal test required",
                    )
                    st.success("Note saved to Research Queue")

        # Show existing calibration notes
        hyp_df = db.get_hypotheses()
        if not hyp_df.empty:
            calib_notes = hyp_df[hyp_df["hypothesis_text"].str.startswith("[CALIBRATION]", na=False)]
            if not calib_notes.empty:
                for _, row in calib_notes.iterrows():
                    st.markdown(
                        f"""<div style='background:#0a0a0f;border:1px solid #1e1e2e;border-radius:6px;
                        padding:8px 12px;margin-bottom:6px;'>
                        <div style='color:#555570;font-size:11px;'>{row.get("created_at","")[:10]}</div>
                        <div style='color:#e8e8e8;font-size:13px;'>
                          {row["hypothesis_text"].replace("[CALIBRATION] ","")}</div>
                        </div>""",
                        unsafe_allow_html=True,
                    )

    # ── Tab 6: Calibration Monitor ────────────────────────────────────────
    with tab6:
        from modules.calibration_monitor import render as render_calibration
        render_calibration()
