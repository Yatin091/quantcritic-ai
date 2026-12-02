"""Release regression: do not report fees where no fees were charged."""

import pytest
from app.analytics import critique


@pytest.mark.parametrize(
    "fees,net_profit,expected",
    [
        (0, -100, False),
        (0, 0, False),
        (0, 100, False),
        (10, -100, True),
        (10, 0, True),
        (20, 10, True),
        (10, 20, False),
        (10, 10, False),
    ],
)
def test_cost_sensitivity(fees, net_profit, expected):
    metrics = dict(
        total_trades=40,
        net_profit=net_profit,
        total_fees=fees,
        max_drawdown_pct=5,
        max_losing_streak=1,
        ambiguous_bars=0,
    )
    found = [item for item in critique(metrics) if item["code"] == "COST_SENSITIVITY"]
    assert bool(found) is expected
