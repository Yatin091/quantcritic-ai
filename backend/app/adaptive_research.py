"""A bounded second development-only round; never consume validation/holdout results.
Rule mutations are allowlisted and keep market, risk budget, leverage, direction,
and existing exit-management rules. The experiment budget includes the follow-up.
"""

from .schemas import Strategy
from .research_v4 import qualifies


def exit_candidates(original):
    """Alternative exits for non-OB strategies with timed/managed exits only."""
    if not original.position_exit and not original.risk.exit_management:
        return []
    base = original.model_dump(mode="json")
    out = []

    def add(label, kind, fn):
        d = original.model_dump(mode="json")
        fn(d)
        if d == base:
            return
        d["name"] = original.name[:55] + " + " + label[:62]
        try:
            s = Strategy.model_validate(d)
        except ValueError:
            return
        out.append(
            (
                s,
                {
                    "label": label,
                    "kind": kind,
                    "indicator": "EXIT_RULE",
                    "period": 0,
                    "threshold": None,
                    "operator": "greater_than",
                    "timeframe": None,
                    "conditions": {},
                    "rationale": "Controlled exit experiment. Risk budget and entry rules remain unchanged.",
                },
            )
        )

    sl = original.risk.stop_loss
    if sl.type in ("price_distance", "percent", "atr"):
        add(
            "Wider initial stop",
            "wider_stop",
            lambda d: d["risk"]["stop_loss"].update(value=sl.value * 1.5),
        )
    if original.position_exit and original.position_exit.max_holding_bars:
        n = original.position_exit.max_holding_bars
        add(
            "Shorter holding limit",
            "shorter_hold",
            lambda d: d["position_exit"].update(max_holding_bars=max(1, n // 2)),
        )
    tp = original.risk.take_profit
    if tp.type in ("risk_reward", "price_distance", "percent"):
        add(
            "Closer final target",
            "closer_target",
            lambda d: d["risk"]["take_profit"].update(value=tp.value * 0.75),
        )
    return out


def follow_up(original, strategies, development, minimum):
    """Combine a promising development candidate with one new exit mutation.
    Return None when evidence is insufficient. No strategy generated from holdout.
    """
    baseline = development["original"]
    eligible = [
        k
        for k in strategies
        if k != "original" and qualifies(development[k], baseline, minimum)
    ]
    if not eligible:
        return None
    parent = max(
        eligible,
        key=lambda k: (
            development[k]["net_return_pct"],
            -development[k]["max_drawdown_pct"],
            k,
        ),
    )
    s = strategies[parent]
    from .price_action_research import candidates

    if s.schedule:
        from .scheduled_research import candidates as scheduled_candidates

        pool = scheduled_candidates(s) + exit_candidates(s)
    else:
        pool = candidates(s, {}) or exit_candidates(s)

    # Deduplicate by the actual strategy excluding the human label.
    def key(x):
        return x.model_dump_json(exclude={"name"})

    seen = {key(x) for x in strategies.values()}
    # Do not compound the same dimension if the parent changed it already.
    for candidate, meta in pool:
        kind = meta["kind"]
        if (
            kind in ("signal_stop", "wider_stop", "narrower_stop")
            and s.risk.stop_loss != original.risk.stop_loss
        ):
            continue
        if (
            kind in ("closer_target", "farther_target")
            and s.risk.take_profit != original.risk.take_profit
        ):
            continue
        if kind == "shorter_hold" and s.position_exit != original.position_exit:
            continue
        if kind in ("retest_window", "wick_threshold") and (
            s.sequence != original.sequence or s.setups != original.setups
        ):
            continue
        if kind == "schedule_time" and s.schedule != original.schedule:
            continue
        if key(candidate) in seen:
            continue
        meta = {
            **meta,
            "label": "Follow-up: " + meta["label"],
            "parent_id": parent,
            "round": 2,
            "rationale": f"Development-only follow-up to {parent}, which had {development[parent]['total_trades']} trades and stronger return without higher drawdown than original. "
            + (
                "Test the next distinct price-action rule with other parent rules preserved."
                if meta["indicator"] == "PRICE_ACTION"
                else meta["rationale"]
            ),
        }
        return candidate, meta
    return None
