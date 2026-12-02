import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from app.schemas import BacktestRequest, Candle, Strategy, Settings
from app.multitimeframe import Timeline, MultiSequencePool
from app.backtester import run
from app.market_data import demo

ROOT = Path(__file__).resolve().parents[1]


def req(n):
    return BacktestRequest.model_validate_json(
        (ROOT / "examples" / f"final_test_{n}.json").read_text()
    )


def candle(i, ms=300000, o=100, h=110, l=90, c=100):
    return Candle(timestamp=i * ms, open=o, high=h, low=l, close=c, volume=1)


@pytest.mark.parametrize("n", [3, 4, 7])
def test_corrected_requests_validate(n):
    x = req(n)
    assert x.data.count in (70080, 210240, 4380)
    assert x.settings.initial_capital == 10000
    if n in (3, 4):
        assert x.strategy.setup_tracking == "parallel"
    if n == 4:
        assert x.strategy.entries.long.conditions[0].left == "close_1h"
    if n == 7:
        assert x.strategy.entries.long.conditions[0].left == "close_1d"


def test_native_price_no_lookahead():
    s = req(4).strategy
    bars = [candle(i, o=100 + i, h=101 + i, l=99 + i, c=100 + i) for i in range(25)]

    def aligned(b):
        return Timeline(s, b).features(pd.DataFrame([x.model_dump() for x in b]))[
            "close_1h"
        ]

    f = aligned(bars)
    assert np.isnan(f[:11]).all()
    assert (f[11:23] == 111).all()
    assert f[23] == 123
    np.testing.assert_allclose(f[:17], aligned(bars[:17]), equal_nan=True)


def test_overlapping_seeds_preserve_later_valid_setup():
    d = req(4).strategy.model_dump()
    d.update(
        direction="long",
        setups=None,
        entries=None,
        indicators=[],
        sequence=[
            {
                "id": "gap",
                "event": "fvg",
                "direction": "bullish",
                "timeframe": "5m",
                "fvg_mode": "confirmed_gap",
            },
            {
                "id": "ret",
                "event": "zone_retest",
                "direction": "bullish",
                "reference": "$gap.zone",
                "timeframe": "5m",
                "within_bars": 5,
                "first_touch_only": True,
                "confirmation": "wick_rejection",
                "wick_fraction": 0.5,
            },
        ],
        invalidation=None,
    )
    d["risk"]["stop_loss"] = {"type": "percent", "value": 1}
    d["risk"]["exit_management"] = None
    s = Strategy.model_validate(d)
    pool = MultiSequencePool(s)

    def gap(lo, hi):
        return {
            ("fvg_confirmed", "bullish"): {
                "low": lo,
                "high": hi,
                "zone": {"bottom": lo, "top": hi},
                "gap_percent": 1,
            }
        }

    def step(i, bar, events):
        return pool.advance(i, bar, {"5m": (bar, events)})

    # Older zone far below, new zone can complete first.
    assert not step(0, candle(0, o=130, h=132, l=129, c=131), gap(90, 95))
    assert not step(1, candle(1, o=130, h=132, l=129, c=131), gap(110, 115))
    assert len(pool.active) == 2
    results = step(2, candle(2, o=118, h=121, l=110, c=120), {})
    assert len(results) == 1 and results[0]["gap"]["low"] == 110
    assert len(pool.active) == 1
    # first touch of the older zone without wick rejection consumes it
    assert not step(3, candle(3, o=95, h=99, l=94, c=98), {})
    assert not pool.active
    assert pool.stats["stage_1"] == 2 and pool.stats["completed"] == 1


def test_warmup_no_pre_window_trades():
    x = req(7)
    bars = demo(x.strategy.market, 3000)
    out = run(x.strategy, bars, x.settings, trade_start=1500)
    assert all(t["entry_bar"] >= 1500 for t in out["trades"])
    assert (
        out["signal_diagnostics"]["indicator_coverage"]["ema200_daily"][
            "leading_unavailable_bars"
        ]
        == 0
    )
    assert len(out["equity"]) == 1500
