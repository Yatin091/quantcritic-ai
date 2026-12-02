"""One-rule, development-only hypotheses for explicit OB/wick sequences."""

from .schemas import Strategy


def candidates(original, evidence):
    if not any(x.event == "order_block" for x in original.all_steps()) or not any(
        x.confirmation == "wick_rejection" for x in original.all_steps()
    ):
        return []
    base = original.model_dump(mode="json")
    risk = base["risk"]
    out = []

    def add(label, reason, kind, fn):
        data = original.model_dump(mode="json")
        fn(data)
        if data == base:
            return
        data["name"] = original.name[:55] + " + " + label[:62]
        try:
            s = Strategy.model_validate(data)
        except ValueError:
            return
        out.append(
            (
                s,
                dict(
                    label=label,
                    rationale=reason,
                    indicator="PRICE_ACTION",
                    period=0,
                    operator="greater_than",
                    threshold=None,
                    timeframe=None,
                    kind=kind,
                    conditions={},
                ),
            )
        )

    def change_stop(d):
        r = d["risk"]
        r["stop_loss"] = {"type": "signal_candle", "value": 1, "buffer_percent": 0}
        if r["take_profit"]["type"] != "fixed_points":
            r["point_size"] = r["point_size_source"] = None
        if r["take_profit"]["type"] != "fixed_pips":
            r["pip_size"] = None

    count = evidence.get("trades", 0)
    inside = evidence.get("stop_inside_signal", 0)
    add(
        "Stop at rejection candle extreme",
        f"Development: {inside}/{count} recorded stops were inside the signal protective extreme. Test signal-candle SL with the original target and risk budget.",
        "signal_stop",
        change_stop,
    )

    def change_steps(d, key, fn):
        seqs = (
            [d["sequence"]]
            if not d.get("setups")
            else [s["sequence"] for s in d["setups"].values()]
        )
        for seq in seqs:
            for step in seq:
                if step["confirmation"] == "wick_rejection":
                    step[key] = fn(step[key])

    add(
        "Double rejection retest window",
        "Test whether more time to revisit the confirmed zone changes results. All other rules unchanged.",
        "retest_window",
        lambda d: change_steps(d, "within_bars", lambda v: min(1000, v * 2)),
    )
    add(
        "Stronger rejection wick",
        "Test a stricter wick threshold, increased by 10 percentage points (capped at 95%).",
        "wick_threshold",
        lambda d: change_steps(
            d, "wick_fraction", lambda v: max(v, min(0.95, v + 0.1))
        ),
    )
    if risk["stop_loss"]["type"] in (
        "price_distance",
        "fixed_points",
        "fixed_pips",
        "percent",
    ):
        add(
            "Wider stop distance",
            "Test 1.5 times original stop distance while keeping target and monetary risk unchanged.",
            "wider_stop",
            lambda d: d["risk"]["stop_loss"].update(
                value=d["risk"]["stop_loss"]["value"] * 1.5
                if d["risk"]["point_size_source"] != "exchange_tick_size"
                else round(d["risk"]["stop_loss"]["value"] * 1.5)
            ),
        )
    if risk["take_profit"]["type"] in (
        "price_distance",
        "fixed_points",
        "fixed_pips",
        "percent",
        "risk_reward",
    ):
        add(
            "Closer profit target",
            "Test 60% of the original target distance or R value, without changing stop or risk budget.",
            "closer_target",
            lambda d: d["risk"]["take_profit"].update(
                value=d["risk"]["take_profit"]["value"] * 0.6
                if d["risk"]["point_size_source"] != "exchange_tick_size"
                else round(d["risk"]["take_profit"]["value"] * 0.6)
            ),
        )
    return out
