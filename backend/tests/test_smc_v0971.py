"""Regression of side gates, sweep polarity and quote-price offsets."""

import copy, json
from pathlib import Path
import numpy as np
import pytest
from pydantic import ValidationError
from app.schemas import Strategy, BacktestRequest
from app.semantic_audit import audit, assert_consistent, RequirementMismatch
from app.backtester import run
from app.execution_audit import audit_ledger
from app.multitimeframe import Timeline, MultiSequence
from test_v096 import bars, ZERO

ROOT = Path(__file__).resolve().parents[1]
PROMPT = """BTCUSDT mein mujhe 5 minute timeframe par scalping karni hai.
1 hour timeframe ki last confirmed EMA 200 se market direction decide karo. Price EMA 200 ke upar ho toh sirf BUY setup allow karo, neeche ho toh sirf SELL setup allow karo.
BUY ke liye pehle 5 minute timeframe par sell-side liquidity sweep detect karo. Uske baad maximum 10 candles ke andar bullish CHoCH banna chahiye.
SELL ke liye exact opposite rules use karo.
BUY ka stop loss swept low ke 50 USDT price points neeche aur SELL ka stop loss swept high ke 50 USDT price points upar rakho.
Target 3R rakho. No leverage."""


def request():
    return json.loads((ROOT / "examples/smc_acceptance_v0971.json").read_text())


def test_bad_generated_draft_rejected():
    d = request()["strategy"]
    assert audit(PROMPT, d)["mismatched"] == 0
    d["bias"] = {
        "mode": "any",
        "conditions": [
            d["entries"]["long"]["conditions"][0],
            d["entries"]["short"]["conditions"][0],
        ],
    }
    d["entries"] = None
    d["risk"]["stop_loss"] = {"type": "price_distance", "value": 50}
    for side, direction in [("long", "bearish"), ("short", "bullish")]:
        d["setups"][side]["sequence"][0]["direction"] = direction
    assert audit(PROMPT, d)["mismatched"] == 9
    with pytest.raises(RequirementMismatch):
        assert_consistent(PROMPT, d)


@pytest.mark.parametrize(
    "field,value",
    [
        ("short_reference", "$missing.high"),
        ("buffer_percent", 1),
        ("type", "price_distance"),
    ],
)
def test_invalid_reference_buffer_contract(field, value):
    d = request()["strategy"]
    d["risk"]["stop_loss"][field] = value
    with pytest.raises(ValidationError):
        Strategy.model_validate(d)


@pytest.mark.parametrize(
    "ema,side,stop,target",
    [(900, "long", 800, 1600), (1100, "short", 1200, 400), (1000, None, None, None)],
)
def test_direction_gate_and_reference_offset(monkeypatch, ema, side, stop, target):
    # Isolate signal dispatch and risk math; do not claim this mocks real SMC detection.
    d = request()["strategy"]
    d["risk"]["exit_management"] = None
    cs = bars([(1000, 1002, 998, 1000)] * 4)

    def fake_features(self, frame):
        return {
            "close": np.array([1000.0] * len(cs)),
            "ema_htf": np.array([float(ema)] * len(cs)),
        }

    def completed(self, i, c, events):
        return {"sweep": {"low": 850.0, "high": 1150.0}} if i == 0 else None

    monkeypatch.setattr(Timeline, "features", fake_features)
    monkeypatch.setattr(MultiSequence, "advance", completed)
    req = BacktestRequest(
        strategy=d, data={"source": "inline", "candles": cs}, settings=ZERO
    )
    out = run(req.strategy, cs, ZERO)
    if side is None:
        assert not out["trades"]
        return
    t = out["trades"][0]
    assert t["direction"] == side and t["stop"] == stop and t["target"] == target
    assert t["planned_risk"] <= 100
    assert audit_ledger(req, out)["status"] == "PASS"
    altered = copy.deepcopy(out)
    altered["trades"][0]["events"]["sweep"]["low" if side == "long" else "high"] += 1
    assert audit_ledger(req, altered)["status"] == "FAIL"
