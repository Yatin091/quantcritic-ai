"""Compare exact historical backtest exports from CLI and frontend.
Does not compare downsampled equity arrays or UI chart payloads.
"""

import argparse, json, math
from pathlib import Path
from .schemas import BacktestRequest


def compare(a, b):
    checks = {}
    details = {}

    def eq(x, y):
        if type(x) is bool or type(y) is bool:
            return x == y
        if isinstance(x, (float, int)) and isinstance(y, (float, int)):
            return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-8)
        if isinstance(x, dict) and isinstance(y, dict):
            return x.keys() == y.keys() and all(eq(x[k], y[k]) for k in x)
        if isinstance(x, list) and isinstance(y, list):
            return len(x) == len(y) and all(eq(i, j) for i, j in zip(x, y))
        return x == y

    for key in (
        "engine_version",
        "run_request",
        "dataset",
        "metrics",
        "initial_capital",
        "final_capital",
        "trades",
    ):
        if a.get(key) is None or b.get(key) is None:
            checks[key] = "MISSING"
            continue
        x, y = a[key], b[key]
        if key == "run_request":
            x = BacktestRequest.model_validate(x).model_dump(mode="json")
            y = BacktestRequest.model_validate(y).model_dump(mode="json")
        checks[key] = "MATCH" if eq(x, y) else "DIFFERENT"
        if key == "trades" and checks[key] == "DIFFERENT":
            details["trade_counts"] = [len(x), len(y)]
            details["first_different_trade"] = next(
                (i + 1 for i, (l, r) in enumerate(zip(x, y)) if not eq(l, r)), None
            )
    return {
        "status": "FAIL"
        if "DIFFERENT" in checks.values()
        else "PARTIAL"
        if "MISSING" in checks.values()
        else "PASS",
        "checks": checks,
        "details": details,
        "scope": "Exact version, request, dataset, all trade records and reported metrics; not independent proof of market correctness. Chart and equity previews intentionally excluded.",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cli_result", type=Path)
    p.add_argument("frontend_result", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    r = compare(
        json.loads(a.cli_result.read_text()), json.loads(a.frontend_result.read_text())
    )
    raw = json.dumps(r, indent=2)
    print(raw)
    if a.output:
        a.output.write_text(raw + "\n")
    raise SystemExit(0 if r["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
