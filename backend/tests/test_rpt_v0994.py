import copy, json
from pathlib import Path
import pytest
from app.schemas import Strategy, Settings, BacktestRequest
from app.backtester import run
from app.flexible import flexible_strategy
from app.execution_audit import audit_ledger
from app.market_audit import audit_market
from app.analytics import summarize, critique
from app.research_v4 import ResearchOptions
from app.research_analyst import research_v9
from test_position_sizing_v0992 import strategy, ST, mirror, request
from test_scheduled_v098 import bars, STEP


def rpt(s, pct):
    d = s.model_dump()
    d["risk"].update(
        sizing_policy="rpt_research",
        account_risk_percent=pct,
        account_risk_usdt=None,
        fixed_quantity=None,
        max_notional_multiple=None,
    )
    return Strategy.model_validate(d)


@pytest.mark.parametrize("scheduled", [True, False])
@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("costs", [False, True])
def test_rpt_exact(scheduled, side, costs):
    s = strategy(1, scheduled=scheduled)
    if not scheduled and side == -1:
        d = s.model_dump()
        d.update(
            direction="short",
            entry={
                "mode": "all",
                "conditions": [
                    {"left": "close", "operator": "less_than", "right": "open"}
                ],
            },
        )
        s = Strategy.model_validate(d)
    st = Settings(
        initial_capital=10000, fee_bps=4 if costs else 0, slippage_bps=2 if costs else 0
    )
    cs = mirror(
        side,
        (87990, 88000, 87990, 88000),
        (88000, 88020, 87700, 87800),
        (87800, 87850, 87700, 87800),
    )
    ts = []
    for p in (1, 3):
        a = rpt(s, p)
        r = run(a, cs, st)
        t = r["trades"][0]
        z = t["position_sizing"]
        ts.append(t)
        assert t["planned_risk"] == pytest.approx(100 * p)
        assert t["net_pnl"] == pytest.approx(-100 * p)
        assert (
            z["sizing_mode"] == "rpt_research"
            and z["limits"] == []
            and z["permitted_exposure_multiple"] is None
        )
        assert z["effective_risk_pct"] == pytest.approx(p)
        assert audit_ledger(request(a, cs, st), r)["status"] == "PASS"
        assert audit_market(request(a, cs, st), r, cs)["failed"] == 0
        assert any(
            x["code"] == "RPT_RESEARCH_MODEL" for x in critique(summarize(r, "5m"))
        )
        if not costs:
            assert t["quantity"] == pytest.approx(0.5 * p)
    assert ts[1]["quantity"] == pytest.approx(3 * ts[0]["quantity"])


def test_compounding():
    # Monday and Tuesday, continuous 5m candles; two scheduled signals and stop fills.
    from datetime import datetime, timezone

    start = int(datetime(2026, 11, 23, tzinfo=timezone.utc).timestamp() * 1000)
    rows = [(88000, 88010, 87990, 88000)] * 291
    for i in (0, 288):
        rows[i] = (87990, 88000, 87990, 88000)
        rows[i + 1] = (88000, 88020, 87700, 87800)
    cs = [
        c.model_copy(update={"timestamp": start + i * STEP})
        for i, c in enumerate(bars(*rows))
    ]
    a = rpt(strategy(1), 3)
    r = run(a, cs, ST)
    assert len(r["trades"]) == 2
    assert [t["position_sizing"]["equity"] for t in r["trades"]] == pytest.approx(
        [10000, 9700]
    )
    assert [t["planned_risk"] for t in r["trades"]] == pytest.approx([300, 291])
    assert [t["quantity"] for t in r["trades"]] == pytest.approx([1.5, 1.455])
    assert audit_ledger(request(a, cs, ST), r)["status"] == "PASS"
    bad = copy.deepcopy(r)
    bad["trades"][0]["position_sizing"]["executed_quantity"] = 0.1
    assert audit_ledger(request(a, cs, ST), bad)["status"] == "FAIL"


def test_prompt_without_sizing():
    s = flexible_strategy(
        "Trade BTCUSDT on 5m. Daily UTC candle at 00:00. Bullish long, bearish short, doji skip. Stop loss 200 USDT price distance. Take profit 1200 USDT price distance. Risk-to-reward ratio 1:6. One trade per UTC day. One open position. Next candle open. Profit lock at 3R: move stop to +1.25R on touch. Trade only on weekdays (UTC)."
    )
    assert (
        s
        and s["risk"]["account_risk_percent"] == 1
        and s["risk"]["exit_management"]["stop_locks"][0]["lock_r"] == 1.25
    )
    assert len(s["schedule"]["allowed_weekdays"]) == 5
    assert rpt(Strategy.model_validate(s), 25).risk.account_risk_percent == 25
    for pct in (0, 101):
        with pytest.raises(ValueError):
            rpt(Strategy.model_validate(s), pct)


def test_research_policy_preserved(monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_RESEARCH_MEMORY", "0")
    d = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "examples/scheduled_risk_3pct_2y_api.json"
        ).read_text()
    )
    d["data"] = {"source": "demo", "count": 15000}
    req = BacktestRequest.model_validate(d)
    req.strategy = rpt(req.strategy, 3)
    r = research_v9(
        req, False, ResearchOptions(experiments=2, folds=2, simulations=100)
    )
    assert r["analyst"]["selection_locked_before_holdout"]
    for exp in r["experiments"]:
        s = Strategy.model_validate(exp["strategy"])
        assert (
            s.risk.sizing_policy == "rpt_research"
            and s.risk.account_risk_percent == 3
            and s.risk.max_notional_multiple is None
        )
        assert s.schedule.allowed_weekdays == req.strategy.schedule.allowed_weekdays
        for k in ("development", "validation"):
            z = exp[k]["position_sizing"]
            if z:
                assert (
                    z["mean_effective_risk_pct"] == pytest.approx(3)
                    and z["capital_limited_trades"] == 0
                )
