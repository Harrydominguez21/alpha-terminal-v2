"""Reasoning trace validation and Brier scoring — Packet 02."""
import json
import logging

logger = logging.getLogger(__name__)


class IdeaRejected(Exception):
    """Raised when a trade idea trace fails validation."""
    def __init__(self, reasons):
        if isinstance(reasons, list):
            self.reasons = reasons
            super().__init__("; ".join(reasons))
        else:
            self.reasons = [str(reasons)]
            super().__init__(str(reasons))


def validate_disconfirmers(trace: dict) -> dict:
    """Enforce disconfirmer count and severity rules. Mutates trace on confidence downgrade."""
    disconfirmers = trace.get("disconfirming_evidence", [])
    if len(disconfirmers) < 2:
        raise IdeaRejected("Fewer than 2 disconfirmers provided")
    high_count = sum(1 for d in disconfirmers if d.get("severity") == "high")
    if high_count >= 2:
        raise IdeaRejected("Too many high-severity disconfirmers")
    if high_count == 1:
        trace["confidence_downgrade"] = True
    return trace


def reasoning_completeness_check(trace: dict) -> dict:
    """Full structural validation of a reasoning trace. Raises IdeaRejected on failure."""
    required_fields = [
        "regime_gate", "setup_trigger", "evidence_stack",
        "disconfirming_evidence", "base_rate", "alternatives_considered",
        "kill_criteria", "catalyst_path", "priors",
    ]
    failures = []
    for field in required_fields:
        if field not in trace or trace[field] is None:
            failures.append(f"Missing field: {field}")
    if len(trace.get("disconfirming_evidence", [])) < 2:
        failures.append("Fewer than 2 disconfirmers")
    if len(trace.get("kill_criteria", [])) < 2:
        failures.append("Fewer than 2 kill criteria")
    br = trace.get("base_rate", {})
    if br.get("precedent_n", 0) == 0 and "note" not in br:
        failures.append("Base rate neither has precedent nor declares absence")
    if len(trace.get("alternatives_considered", [])) == 0:
        failures.append("No alternatives considered")
    priors = trace.get("priors", {})
    if "prior_probability_win" not in priors or "posterior_after_evidence" not in priors:
        failures.append("Missing prior or posterior")
    if failures:
        _log_rejection(trace, failures)
        raise IdeaRejected(failures)
    return trace


def _log_rejection(trace: dict, failures: list):
    try:
        from engine import database as db
        db.log_idea_rejection(
            rejection_reasons="; ".join(failures),
            partial_trace_json=json.dumps(trace),
        )
    except Exception as exc:
        logger.warning("Could not log rejection: %s", exc)


def criterion_fires(criterion_text: str, market_data: dict):
    """Return True if criterion fires, False if not, None if cannot auto-evaluate."""
    import re
    text_up = criterion_text.strip().upper()

    m = re.match(r"VIX\s*>\s*([\d.]+)", text_up)
    if m:
        return market_data.get("VIX", 0) > float(m.group(1))

    m = re.match(r"VIX\s*<\s*([\d.]+)", text_up)
    if m:
        return market_data.get("VIX", 0) < float(m.group(1))

    return None


def check_kill_criteria_daily(open_trades, market_data: dict) -> list:
    """Check all open trades' kill criteria against market_data. Returns list of fired dicts."""
    fired_events = []
    for trade in open_trades:
        criteria = trade.get("kill_criteria", [])
        if isinstance(criteria, str):
            try:
                criteria = json.loads(criteria)
            except Exception:
                continue
        for criterion in (criteria or []):
            result = criterion_fires(criterion, market_data)
            if result is True:
                fired_events.append({
                    "trade_id": trade.get("id"),
                    "ticker": trade.get("ticker", "?"),
                    "direction": trade.get("direction", "?"),
                    "entry": trade.get("entry", 0),
                    "actual_pl": trade.get("actual_pl"),
                    "criterion": criterion,
                })
    return fired_events


def compute_brier_score(trade: dict):
    """Return Brier score for a closed trade, or None if posterior is unavailable."""
    outcome = 1 if (trade.get("actual_pl", 0) or 0) > 0 else 0
    posterior = None
    trace_json = trade.get("reasoning_trace_json")
    if trace_json:
        try:
            trace = json.loads(trace_json)
            posterior = trace.get("priors", {}).get("posterior_after_evidence")
        except Exception:
            pass
    if posterior is None:
        posterior = trade.get("posterior_probability")
    if posterior is None:
        return None
    return (float(posterior) - outcome) ** 2
