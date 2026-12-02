import copy, json
from pathlib import Path
from datetime import datetime, timezone
import pytest
from app.schemas import Strategy, Settings, BacktestRequest
from app.backtester import run
from app.execution_audit import audit_ledger
from app.market_audit import audit_market
from app.research_v4 import monte_carlo, trade_returns, ResearchOptions
from app.research_analyst import research_v9
from test_position_sizing_v0992 import strategy, ST, mirror, request
from test_scheduled_v098 import bars, STEP


def fixed(s, pct):
    d = s.model_dump()
    d["risk"].update(
        sizing_policy="rpt_initial",
        account_risk_percent=pct,
        account_risk_usdt=None,
        fixed_quantity=None,
        max_notional_multiple=None,
    )
    return Strategy.model_validate(d)


@pytest.mark.parametrize("pct", [1, 3])
@pytest.mark.parametrize("costs", [False, True])
@pytest.mark.parametrize("scheduled", [True, False])
def test_fixed_base_after_win_and_loss(pct, costs, scheduled):
    # Three days: first target, then two stops. Only signal candles bullish.
    start = int(datetime(2026, 11, 23, tzinfo=timezone.utc).timestamp() * 1000)
    rows = [(88000, 88010, 87990, 88000)] * 580
    for i in (0, 288, 576):
        rows[i] = (87990, 88000, 87990, 88000)
        rows[i + 1] = (
            (88000, 90000, 87990, 88000) if i == 0 else (88000, 88020, 87000, 88000)
        )
    cs = [
        c.model_copy(update={"timestamp": start + i * STEP})
        for i, c in enumerate(bars(*rows))
    ]
    s = fixed(strategy(1, scheduled=scheduled), pct)
    st = Settings(
        initial_capital=10000, fee_bps=4 if costs else 0, slippage_bps=2 if costs else 0
    )
    r = run(s, cs, st)
    ts = r["trades"]
    assert len(ts) == 3
    assert ts[0]["net_pnl"] > 0 and ts[1]["net_pnl"] < 0
    assert [t["planned_risk"] for t in ts] == pytest.approx([100 * pct] * 3)
    assert [t["position_sizing"]["risk_base"] for t in ts] == [10000] * 3
    assert [t["position_sizing"]["equity"] for t in ts] == pytest.approx(
        [10000, 10000 + ts[0]["net_pnl"], 10000 + ts[0]["net_pnl"] + ts[1]["net_pnl"]]
    )
    assert [t["position_sizing"]["requested_risk_pct"] for t in ts] == pytest.approx(
        [pct] * 3
    )
    assert ts[1]["net_pnl"] == pytest.approx(-100 * pct)
    if not costs:
        assert [t["quantity"] for t in ts] == pytest.approx([0.5 * pct] * 3)
    assert audit_ledger(request(s, cs, st), r)["status"] == "PASS"
    assert audit_market(request(s, cs, st), r, cs)["failed"] == 0
    bad = copy.deepcopy(r)
    bad["trades"][1]["position_sizing"]["risk_base"] = bad["trades"][1][
        "position_sizing"
    ]["equity"]
    assert audit_ledger(request(s, cs, st), bad)["status"] == "FAIL"


def test_noncompounding_bootstrap():
    values = trade_returns(
        {"initial_capital": 10000, "trades": [{"net_pnl": 100}] * 10}, fixed_base=True
    )
    assert values == [0.01] * 10
    m = monte_carlo(values, 100, 42, fixed_base=True)
    assert m["return_median_pct"] == pytest.approx(10)
    assert "starting_balance" in m["method"]
    assert monte_carlo([-0.2] * 10, 100, 42, fixed_base=True)[
        "return_median_pct"
    ] == pytest.approx(-100)


def test_scheduled_research_fixed_base(monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_MEMORY", "0")
    d = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "examples/scheduled_rpt_3pct_v0994.json"
        ).read_text()
    )
    d["data"] = {"source": "demo", "count": 15000}
    req = BacktestRequest.model_validate(d)
    req.strategy = fixed(req.strategy, 3)
    r = research_v9(
        req, False, ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert r["analyst"]["selection_locked_before_holdout"]
    for exp in r["experiments"]:
        assert exp["strategy"]["risk"]["sizing_policy"] == "rpt_initial"
        for k in ("development", "validation"):
            z = exp[k]["position_sizing"]
            if z:
                assert (
                    z["mean_effective_risk_pct"] == pytest.approx(3)
                    and z["fixed_initial_rpt_trades"] == z["trades_with_evidence"]
                )
