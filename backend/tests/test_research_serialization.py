import json

import numpy as np
import pytest

from app.research_api import _numpy_json_default


def test_research_numpy_serialization():
    event = {
        "result": {
            "robustness": {
                "checks": {
                    "validation_positive_return": np.bool_(True),
                    "validation_drawdown_ok": np.bool_(False),
                }
            },
            "total_trades": np.int64(1350),
            "net_return": np.float64(123.46),
            "values": np.array([1, 2, 3]),
        }
    }

    result = json.loads(
        json.dumps(
            event,
            default=_numpy_json_default,
            allow_nan=False,
        )
    )["result"]

    assert result["robustness"]["checks"]["validation_positive_return"] is True
    assert result["robustness"]["checks"]["validation_drawdown_ok"] is False
    assert result["total_trades"] == 1350
    assert result["net_return"] == 123.46
    assert result["values"] == [1, 2, 3]


def test_invalid_objects_are_rejected():
    with pytest.raises(TypeError):
        json.dumps(object(), default=_numpy_json_default)


def test_nonfinite_values_are_rejected():
    with pytest.raises(ValueError):
        json.dumps(
            np.float32(float("nan")),
            default=_numpy_json_default,
            allow_nan=False,
        )
