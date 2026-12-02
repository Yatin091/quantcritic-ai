"""Independent synthetic checks for holding, exits and fail-closed interpretation."""

import copy, json
import pytest
from app.schemas import Strategy, Settings, Candle, BacktestRequest, INTERVAL_MS
from app.backtester import run
from app.execution_audit import audit_ledger
from app.semantic_audit import audit, preflight, assert_consistent
from app.flexible import flexible_strategy
from app import intelligence as intel
from app import agent
from app.research_presentation import evidence_svg

ZERO = Settings(fee_bps=0, slippage_bps=0)


def group(left, op, right):
    return {
        "mode": "all",
        "conditions": [{"left": left, "operator": op, "right": right}],
    }


def base(direction="long", tf="5m"):
    return {
        "name": "Holding test",
        "market": {"symbol": "ETHUSDT", "timeframe": tf},
        "direction": direction,
        "entry": group("close", "equal_to", 100),
        "risk": {
            "account_risk_percent": 1,
            "stop_loss": {"type": "percent", "value": 5},
            "take_profit": {"type": "none"},
        },
        "position_exit": {"max_holding_bars": 2},
    }


def bars(rows, tf="5m"):
    return [
        Candle(timestamp=i * INTERVAL_MS[tf], open=o, high=h, low=l, close=c, volume=1)
        for i, (o, h, l, c) in enumerate(rows)
    ]


@pytest.mark.parametrize(
    "side,rows,expected",
    [
        (
            "long",
            [
                (100, 100, 100, 100),
                (100, 102, 99, 101),
                (101, 104, 100, 103),
                (104, 130, 90, 105),
            ],
            104,
        ),
        (
            "short",
            [
                (100, 100, 100, 100),
                (100, 101, 98, 99),
                (99, 100, 96, 97),
                (96, 120, 80, 95),
            ],
            96,
        ),
    ],
)
def test_time_exit_next_open(side, rows, expected):
    s = Strategy.model_validate(base(side))
    cs = bars(rows)
    r = run(s, cs, ZERO)
    t = r["trades"][0]
    assert (
        t["exit_reason"] == "time_exit"
        and t["exit"] == expected
        and t["target"] is None
    )
    assert t["exit_timestamp"] - t["entry_timestamp"] == 2 * 300000
    assert t["exit_signal_close_timestamp"] == t["exit_timestamp"]
    assert (
        audit_ledger(
            BacktestRequest(
                strategy=s, data={"source": "inline", "candles": cs}, settings=ZERO
            ),
            r,
        )["status"]
        == "PASS"
    )
    json.dumps(r, allow_nan=False)


def test_condition_uses_confirmed_close_not_wick():
    d = base()
    d["position_exit"] = {"long": group("close", "greater_than", 102)}
    s = Strategy.model_validate(d)
    cs = bars(
        [
            (100, 100, 100, 100),
            (100, 104, 99, 101),
            (101, 104, 100, 103),
            (105, 110, 90, 100),
        ]
    )
    t = run(s, cs, ZERO)["trades"][0]
    assert (
        t["exit_bar"] == 3 and t["exit"] == 105 and t["exit_reason"] == "condition_exit"
    )


def test_stop_gap_precedes_pending_exit():
    t = run(
        Strategy.model_validate(base()),
        bars(
            [
                (100, 100, 100, 100),
                (100, 102, 99, 101),
                (101, 103, 100, 102),
                (94, 110, 90, 100),
            ]
        ),
        ZERO,
    )["trades"][0]
    assert t["exit_reason"] == "stop_gap" and t["exit"] == 94


def test_stop_during_signal_bar_precedes_rule():
    t = run(
        Strategy.model_validate(base()),
        bars([(100, 100, 100, 100), (100, 104, 94, 103), (104, 110, 100, 105)]),
        ZERO,
    )["trades"][0]
    assert t["exit_reason"] == "stop" and t["exit"] == 95


def test_no_target_partial_runner_and_gap():
    d = base()
    d["position_exit"] = {"max_holding_bars": 1}
    d["risk"]["exit_management"] = {
        "partial_targets": [{"at_r": 1, "quantity_percent": 50}]
    }
    s = Strategy.model_validate(d)
    t = run(
        s, bars([(100, 100, 100, 100), (100, 102, 99, 101), (107, 108, 90, 103)]), ZERO
    )["trades"][0]
    assert [f["reason"] for f in t["exit_fills"]] == ["partial_target", "time_exit"]
    assert [f["price"] for f in t["exit_fills"]] == [105, 107]
    assert t["weighted_exit_price"] == 106 and t["remaining_quantity"] == 0


def test_trailing_runner_no_target():
    d = base()
    d.pop("position_exit")
    d["risk"]["exit_management"] = {
        "trailing_stop": {"type": "price_distance", "value": 2, "activation_r": 0}
    }
    t = run(
        Strategy.model_validate(d),
        bars([(100, 100, 100, 100), (100, 104, 99, 103), (103, 104, 100, 101)]),
        ZERO,
    )["trades"][0]
    assert (
        t["exit"] == 101
        and t["target"] is None
        and t["stop_history"][1]["effective_timestamp"] == 600000
    )


def test_swing_can_hold_days_without_artificial_target():
    d = base(tf="4h")
    d["position_exit"] = {"max_holding_bars": 18}
    cs = bars(
        [(100, 100, 100, 100)]
        + [
            (100 + i * 0.1, 101 + i * 0.1, 99 + i * 0.1, 100.1 + i * 0.1)
            for i in range(20)
        ],
        "4h",
    )
    t = run(Strategy.model_validate(d), cs, ZERO)["trades"][0]
    assert (
        t["exit_timestamp"] - t["entry_timestamp"] == 3 * 86400000
        and t["exit_reason"] == "time_exit"
    )


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"max_holding_bars": 0},
        {"short": group("close", "less_than", 90)},
        {"long": group("unknown", "less_than", 90)},
    ],
)
def test_invalid_exits_rejected(bad):
    d = base()
    d["position_exit"] = bad
    with pytest.raises(ValueError):
        Strategy.model_validate(d)


def test_both_sides_need_exit_with_no_target():
    d = base()
    d.pop("entry")
    d["direction"] = "both"
    d["entries"] = {
        "long": group("close", "greater_than", 100),
        "short": group("close", "less_than", 100),
    }
    d["position_exit"] = {"long": group("close", "less_than", 100)}
    with pytest.raises(ValueError):
        Strategy.model_validate(d)


SCALP = "Trade SOLUSDT on 5m. LONG only. EMA(9) crosses above EMA(21). Stop loss 0.4%. Take profit 2R. Exit after 30 minutes. Account risk 50 USDT. No leverage. Next candle open."
SWING = "Trade ETHUSDT on 4h. LONG only. EMA(20) crosses above EMA(50). Stop loss 3%. No fixed target. Exit when close crosses below EMA(50). Maximum holding duration 14 days. Account risk 1%. No leverage. Next candle open."


@pytest.mark.parametrize(
    "prompt,tf,n,tp", [(SCALP, "5m", 6, "risk_reward"), (SWING, "4h", 84, "none")]
)
def test_local_without_provider(prompt, tf, n, tp, tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "m.db"))

    def no_provider(_):
        raise AssertionError("not needed")

    r = intel.parse_adaptive(prompt, no_provider)
    s = r["strategy"]
    assert r["intelligence"]["source"] == "local_rules" and r["requires_user_approval"]
    assert (
        s["market"]["timeframe"] == tf
        and s["position_exit"]["max_holding_bars"] == n
        and s["risk"]["take_profit"]["type"] == tp
    )
    assert not audit(prompt, s)["mismatched"]
    assert intel.stats()["active_examples"] == 0


def test_no_rounded_hold():
    with pytest.raises(ValueError, match="align"):
        flexible_strategy(SCALP.replace("30 minutes", "7 minutes"))


def test_explicit_duration_and_target_cannot_be_dropped():
    d = flexible_strategy(SWING)
    d["position_exit"]["max_holding_bars"] = 12
    d["risk"]["take_profit"] = {"type": "risk_reward", "value": 3}
    assert audit(SWING, d)["mismatched"] >= 2
    assert preflight(SWING + " Take profit 3R.")


def test_known_unsupported_and_unknown_not_silently_learned(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "m.db"))
    d = flexible_strategy(SCALP)
    with pytest.raises(ValueError):
        intel.remember(SCALP + " Use pyramiding.", d, True)
    with pytest.raises(ValueError):
        intel.remember(SCALP.replace("30 minutes", "60 minutes"), d, True)
    r = intel.parse_adaptive(
        SCALP + " Only trade after a proprietary pattern.",
        lambda _: pytest.fail("local must not call provider"),
        "local",
    )
    assert r["strategy"] is None and intel.stats()["active_examples"] == 0


def test_legacy_memory_not_auto_reused(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "m.db"))
    d = flexible_strategy(SCALP)
    prompt = "A reviewed custom scalp setup."
    saved = intel.remember(prompt, d, True)
    with intel.db() as con:
        con.execute("UPDATE examples SET revision=? WHERE id=?", ("old", saved["id"]))
    r = intel.parse_adaptive(prompt, lambda _: pytest.fail("local only"), "local")
    assert r["strategy"] is None
    assert (
        intel.stats()["archived_incompatible_examples"] == 1
        and intel.stats()["active_examples"] == 0
    )


def test_gemini_repairs_dropped_hold(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "m.db"))
    good = flexible_strategy(SWING)
    bad = copy.deepcopy(good)
    bad["position_exit"]["max_holding_bars"] = 1
    seen = []

    def mock(p):
        seen.append(p)
        return {
            "status": "draft",
            "questions": [],
            "assumptions": [],
            "strategy": bad if len(seen) == 1 else good,
        }

    monkeypatch.setattr(agent, "ask_gemini", mock)
    r = agent.parse_strategy(SWING)
    assert len(seen) == 2 and r["strategy"]["position_exit"]["max_holding_bars"] == 84


def test_no_target_evidence_svg():
    t = {
        "entry": 100,
        "exit": 103,
        "stop": 95,
        "target": None,
        "entry_timestamp": 0,
        "exit_timestamp": 300000,
    }
    svg = evidence_svg(
        {
            "bars": [[0, 100, 101, 99, 100], [300000, 100, 104, 99, 103]],
            "display_ms": 300000,
        },
        t,
    )
    assert "<svg" in svg and "TARGET" not in svg


@pytest.mark.parametrize(
    "sl,tp,extra,kind",
    [
        ("20 pips", "40 pips", "Pip size 0.01 USDT.", "fixed_pips"),
        ("200 points", "1000 points", "Point size 1 USDT.", "fixed_points"),
        ("20 ticks", "40 ticks", "", "fixed_points"),
    ],
)
def test_local_unit_distinction(sl, tp, extra, kind):
    p = f"Trade BTCUSDT on 5m. LONG only. EMA(9) crosses above EMA(21). Stop loss {sl}. Take profit {tp}. {extra} Account risk 100 USDT. No leverage. Next candle open."
    d = flexible_strategy(p)
    assert (
        d["risk"]["stop_loss"]["type"] == kind
        and d["risk"]["take_profit"]["type"] == kind
    )
    assert not audit(p, d)["mismatched"]


def test_local_unknown_point_size_is_not_guessed():
    p = "Trade BTCUSDT on 5m. LONG only. EMA(9) crosses above EMA(21). Stop loss 200 points. Take profit 1000 points. Account risk 100 USDT. No leverage. Next candle open."
    assert flexible_strategy(p) is None


def test_local_multitimeframe_donchian():
    p = "Trade SOLUSDT on 5m. LONG only. Close above SMA(50) on 1h. Close above previous 20 candle high. Stop loss 0.5%. Take profit 2R. Account risk 1%. No leverage. Next candle open."
    s = Strategy.model_validate(flexible_strategy(p))
    assert s.indicators[0].timeframe == "1h" and s.entry.conditions[1].right.endswith(
        ".upper[1]"
    )
