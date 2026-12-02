import copy, json
from pathlib import Path
import pytest
from app.schemas import Strategy, Settings, Candle, BacktestRequest
from app.backtester import run
from app.analytics import summarize
from app.market_data import demo
from app import agent
from app.main import app
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
ZERO = Settings(fee_bps=0, slippage_bps=0)


def strategy(mg, side="long", **kw):
    return Strategy.model_validate(
        {
            "name": "Managed test",
            "market": {"timeframe": "5m"},
            "direction": side,
            "entry": {
                "conditions": [{"left": "close", "operator": "equal_to", "right": 100}]
            },
            "risk": {
                "stop_loss": {"type": "percent", "value": 1},
                "take_profit": {"type": "risk_reward", "value": 4},
                "exit_management": mg,
            },
            **kw,
        }
    )


def bars(*rows):
    return [
        Candle(timestamp=i * 300000, open=o, high=h, low=l, close=c, volume=1)
        for i, (o, h, l, c) in enumerate(rows)
    ]


def first(mg, *rows, side="long", settings=ZERO):
    return run(strategy(mg, side), bars((100, 100, 100, 100), *rows), settings)[
        "trades"
    ][0]


def test_partial_then_final_long():
    t = first(
        {
            "partial_targets": [
                {"at_r": 1, "quantity_percent": 25},
                {"at_r": 2, "quantity_percent": 25},
            ]
        },
        (100, 101.5, 99.5, 101),
        (101, 104.5, 100.5, 104),
    )
    assert [x["price"] for x in t["exit_fills"]] == [101, 102, 104]
    assert [x["quantity"] for x in t["exit_fills"]] == [25, 25, 50]
    assert (
        t["net_pnl"] == 275
        and t["weighted_exit_price"] == 102.75
        and t["partial_exit_count"] == 2
    )


def test_partial_then_final_short():
    t = first(
        {"partial_targets": [{"at_r": 1, "quantity_percent": 50}]},
        (100, 100.5, 98.5, 99),
        (99, 99.5, 95, 96),
        side="short",
    )
    assert [x["price"] for x in t["exit_fills"]] == [99, 96] and t["net_pnl"] == 250


def test_breakeven_next_bar_not_current():
    t = first(
        {"breakeven": {"trigger_r": 1}},
        (100, 102, 99.5, 101.5),
        (101.5, 102, 99.8, 100.5),
    )
    assert t["exit"] == 100 and t["net_pnl"] == 0 and t["exit_bar"] == 2
    assert t["stop_history"][1]["effective_timestamp"] == 600000


def test_wick_does_not_activate():
    t = first(
        {"breakeven": {"trigger_r": 1}}, (100, 102, 99.5, 100.5), (100.5, 101, 98.5, 99)
    )
    assert t["exit"] == 99 and len(t["stop_history"]) == 1


def test_trailing_price_distance_never_loosens():
    t = first(
        {"trailing_stop": {"type": "price_distance", "value": 1, "activation_r": 1}},
        (100, 102, 99.5, 101.5),
        (101.5, 102, 100.6, 101),
        (101, 101.4, 100.3, 100.6),
    )
    assert t["exit"] == 100.5 and [x["stop"] for x in t["stop_history"]] == [99, 100.5]


def test_short_trailing_percent():
    t = first(
        {"trailing_stop": {"type": "percent", "value": 1, "activation_r": 1}},
        (100, 100.5, 97.9, 98),
        (98, 99.2, 97.9, 99),
        side="short",
    )
    assert t["exit"] == pytest.approx(98.98)


def test_partial_and_stop_ambiguous_stop_first():
    s = strategy({"partial_targets": [{"at_r": 1, "quantity_percent": 50}]})
    r = run(s, bars((100, 100, 100, 100), (100, 102, 98, 100)), ZERO)
    t = r["trades"][0]
    assert (
        t["exit_reason"] == "stop_ambiguous"
        and len(t["exit_fills"]) == 1
        and r["ambiguous_bars"] == 1
    )


def test_open_gap_partial_precedes_stop():
    t = first(
        {"partial_targets": [{"at_r": 1, "quantity_percent": 50}]},
        (100, 100.5, 99.5, 100.5),
        (102, 102.5, 98, 99),
    )
    assert [x["reason"] for x in t["exit_fills"]] == ["partial_target", "stop"] and t[
        "net_pnl"
    ] == 0


def test_gap_through_managed_stop():
    t = first(
        {"breakeven": {"trigger_r": 1}}, (100, 102, 99.5, 101.5), (98, 100, 97, 99)
    )
    assert t["exit_reason"] == "stop_gap" and t["exit"] == 98


def test_atr_trailing():
    mg = {
        "trailing_stop": {"type": "atr", "value": 0.5, "activation_r": 0, "atr_id": "a"}
    }
    s = strategy(mg, indicators=[{"id": "a", "type": "ATR", "period": 2}])
    r = run(
        s,
        bars(
            (100, 100, 100, 100),
            (100, 102, 99.5, 101),
            (101, 102, 100.5, 101.5),
            (101.5, 102, 99, 100),
        ),
        ZERO,
    )
    t = r["trades"][0]
    assert len(t["stop_history"]) >= 2 and t["stop_history"][1]["stop"] > 99


@pytest.mark.parametrize(
    "mg",
    [
        {},
        {
            "partial_targets": [
                {"at_r": 1, "quantity_percent": 50},
                {"at_r": 2, "quantity_percent": 50},
            ]
        },
        {
            "partial_targets": [
                {"at_r": 2, "quantity_percent": 10},
                {"at_r": 1, "quantity_percent": 10},
            ]
        },
        {"partial_targets": [{"at_r": 4, "quantity_percent": 10}]},
        {
            "trailing_stop": {
                "type": "atr",
                "value": 2,
                "activation_r": 1,
                "atr_id": "missing",
            }
        },
        {"trailing_stop": {"type": "percent", "value": 100, "activation_r": 1}},
        {
            "trailing_stop": {
                "type": "price_distance",
                "value": 1,
                "activation_r": 1,
                "atr_id": "x",
            }
        },
    ],
)
def test_invalid_management(mg):
    with pytest.raises(ValueError):
        strategy(mg)


def test_scheduled_breakeven_supported():
    d = json.loads((ROOT / "examples/scheduled_demo.json").read_text())["strategy"]
    d["risk"]["exit_management"] = {"breakeven": {"trigger_r": 1}}
    assert Strategy.model_validate(d).risk.exit_management.breakeven.trigger_r == 1


def test_cost_and_equity_reconcile():
    s = strategy(
        {
            "partial_targets": [{"at_r": 1, "quantity_percent": 30}],
            "breakeven": {"trigger_r": 1},
        }
    )
    r = run(
        s,
        bars((100, 100, 100, 100), (100, 102, 99.5, 101.5), (101.5, 102, 99.9, 101)),
        Settings(),
    )
    t = r["trades"][0]
    fills = t["exit_fills"]
    assert sum(a["quantity"] for a in fills) == pytest.approx(t["quantity"])
    assert sum(a["entry_fee"] for a in fills) == pytest.approx(t["entry_fee"])
    assert t["gross_pnl"] - t["fees"] == pytest.approx(t["net_pnl"])
    assert r["final_capital"] == pytest.approx(10000 + t["net_pnl"])
    assert r["equity"][-1]["equity"] == pytest.approx(r["final_capital"])
    assert t["planned_risk_percent"] <= 1 and t["exposure_multiple"] <= 1
    assert summarize(r, "5m")["total_trades"] == 1


def test_end_of_data_remainder():
    t = first(
        {"partial_targets": [{"at_r": 1, "quantity_percent": 25}]},
        (100, 102, 99.5, 101.5),
    )
    assert [a["reason"] for a in t["exit_fills"]] == [
        "partial_target",
        "end_of_data",
    ] and t["remaining_quantity"] == 0


def test_api_trade_evidence():
    d = json.loads((ROOT / "examples/managed_bollinger_demo.json").read_text())
    d["data"]["count"] = 500
    response = TestClient(app).post("/api/backtest/visual", json=d)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["trades"] and len(payload["trades"]) == len(
        payload["trade_evidence"]["windows"]
    )
    assert all(t["exit_fills"] and t["stop_history"] for t in payload["trades"])


def test_agent_contract_mock(monkeypatch):
    d = json.loads((ROOT / "examples/managed_bollinger_demo.json").read_text())[
        "strategy"
    ]
    monkeypatch.setattr(
        agent,
        "ask_gemini",
        lambda prompt: {
            "status": "draft",
            "questions": [],
            "assumptions": [],
            "strategy": d,
        },
    )
    out = agent.parse_strategy(
        "Use Bollinger with partial exits and move stop to entry at 1R"
    )
    assert out["strategy"]["risk"]["exit_management"]["breakeven"]["trigger_r"] == 1
