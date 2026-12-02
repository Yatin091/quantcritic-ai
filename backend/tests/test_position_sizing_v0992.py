import copy
import pytest
from decimal import Decimal
from app.schemas import Strategy, Settings, BacktestRequest
from app.flexible import flexible_strategy
from app.backtester import run
from app.position_sizing import size_position
from app.execution_audit import audit_ledger
from app.analytics import summarize, critique
from app.visual import visual_backtest
from test_profit_lock_v099 import BASE, ST, mirror
from test_scheduled_v098 import request

PROMPT = (
    BASE
    + " Profit lock at 3R: move stop to +1.25R on touch. Trade only on weekdays (UTC)."
)


def strategy(risk, wide=False, scheduled=True):
    text = PROMPT.replace("Account risk 1%", f"Account risk {risk}%")
    if wide:
        text = text.replace(
            "1200 USDT price distance", "24000 USDT price distance"
        ).replace("loss 200 USDT price distance", "loss 4000 USDT price distance")
    d = flexible_strategy(text)
    assert d["risk"]["account_risk_percent"] == risk
    assert d["risk"]["exit_management"]["stop_locks"][0]["lock_r"] == 1.25
    if not scheduled:
        d.update(
            direction="long",
            schedule=None,
            entry={
                "mode": "all",
                "conditions": [
                    {"left": "close", "operator": "greater_than", "right": "open"}
                ],
            },
        )
    return Strategy.model_validate(d)


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("costs", [False, True])
def test_exact_prompt_capped(side, costs):
    st = Settings(
        initial_capital=10000, fee_bps=4 if costs else 0, slippage_bps=2 if costs else 0
    )
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88650, 87950, 88500),
        (88500, 88520, 88240, 88260),
    )
    a, b = [run(strategy(r), cs, st) for r in [1, 3]]
    x, y = a["trades"][0], b["trades"][0]
    assert x["quantity"] == y["quantity"] and a["final_capital"] == b["final_capital"]
    z, w = x["position_sizing"], y["position_sizing"]
    assert w["requested_risk_pct"] == 3 and z["requested_risk_pct"] == 1
    assert w["risk_based_quantity"] == pytest.approx(3 * z["risk_based_quantity"])
    assert w["effective_risk_pct"] == z["effective_risk_pct"] < 1
    assert "capital_limit" in w["limits"]
    assert y["stop_history"][1]["stop"] == pytest.approx(y["entry"] + side * 250)
    assert audit_ledger(request(strategy(3), cs, st), b)["status"] == "PASS"
    assert any(d["code"] == "CAPITAL_CAPPED_RISK" for d in critique(summarize(b, "5m")))


@pytest.mark.parametrize("scheduled", [True, False])
def test_uncapped_quantity_increases(scheduled):
    cs = mirror(
        1,
        (87990, 88000, 87990, 88000),
        (88000, 88100, 87900, 88050),
        (88050, 88100, 87900, 88000),
    )
    a, b = [run(strategy(r, wide=True, scheduled=scheduled), cs, ST) for r in [1, 3]]
    x, y = a["trades"][0], b["trades"][0]
    assert y["quantity"] == pytest.approx(3 * x["quantity"])
    assert y["position_sizing"]["effective_risk_pct"] == pytest.approx(3)
    assert not y["position_sizing"]["limits"]
    req = request(strategy(3, wide=True, scheduled=scheduled), cs, ST)
    assert audit_ledger(req, b)["status"] == "PASS"
    bad = copy.deepcopy(b)
    bad["trades"][0]["position_sizing"]["executed_quantity"] /= 2
    assert audit_ledger(req, bad)["status"] == "FAIL"


def test_exchange_rounding():
    qty, info = size_position(
        *map(Decimal, ["1000", "100", "10", "30", "0", "1"]),
        {
            "max_quantity": "5.25",
            "quantity_step": "0.1",
            "min_quantity": "0.1",
            "min_notional": "1",
        },
    )
    assert qty == Decimal("5.2") and info["limits"] == [
        "exchange_max_quantity",
        "quantity_step",
    ]


def test_visual_evidence():
    cs = mirror(
        1,
        (87990, 88000, 87990, 88000),
        (88000, 88650, 87950, 88500),
        (88500, 88520, 88240, 88260),
    )
    req = BacktestRequest.model_validate(request(strategy(3), cs, ST))
    r = visual_backtest(req)
    assert r["engine_version"] == "1.0.3"
    assert r["metrics"]["position_sizing"]["capital_limited_trades"] == 1
    assert r["trades"][0]["position_sizing"]["requested_risk_pct"] == 3
