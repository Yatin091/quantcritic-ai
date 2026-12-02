"""Reproduce exported requests and optionally compare pre-window EMA warm-up.
No data is retained on disk. Output is metrics/diagnostics only.
"""

import argparse, json
from pathlib import Path
from .schemas import BacktestRequest, DataRequest, INTERVAL_MS
from .market_data import fetch, validate
from .backtester import run
from .analytics import summarize
from .research_v4 import fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--warmup-days", type=int, default=0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    req = BacktestRequest.model_validate_json(args.request.read_text())
    if req.data.source != "binance":
        raise SystemExit("This verifier expects an exact Binance request.")
    candles = fetch(req.strategy.market, req.data)

    def report(r, cs, start=0):
        out = run(r.strategy, cs, r.settings, trade_start=start)
        return {
            "metrics": summarize(out, r.strategy.market.timeframe),
            "signals": out.get("signal_diagnostics"),
            "warmup_bars": start,
            "market_sha256": fingerprint(cs[start:]),
            "first_trade": out["trades"][0]["entry_timestamp"]
            if out["trades"]
            else None,
        }

    result = {"request": args.request.name, "corrected": report(req, candles)}
    if args.original:
        old = BacktestRequest.model_validate_json(args.original.read_text())
        if (
            old.data != req.data
            or old.settings != req.settings
            or old.strategy.market != req.strategy.market
        ):
            raise SystemExit("Original and corrected data/settings must match.")
        old.strategy.setup_tracking = "single"
        result["original_rules_single_tracking"] = report(old, candles)
    if args.warmup_days:
        if not 1 <= args.warmup_days <= 1000:
            raise SystemExit("Warmup must be 1–1000 days.")
        if req.strategy.all_steps():
            raise SystemExit(
                "Prehistory audit is intended for indicator-only strategies; setup carry-in needs separate approval."
            )
        ms = INTERVAL_MS[req.strategy.market.timeframe]
        n = args.warmup_days * 86400000 // ms
        if n > 250000:
            raise SystemExit("Warmup exceeds 250,000 bars.")
        start = req.data.start_ms - n * ms
        prefix = fetch(
            req.strategy.market,
            DataRequest(
                source="binance",
                start_ms=start,
                end_ms=req.data.start_ms,
                count=max(50, n),
            ),
        )
        full = validate(prefix + candles, req.strategy.market)
        result["corrected_with_pre_window_history"] = report(req, full, len(prefix))
    output = json.dumps(result, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(output + "\n")
    print(output)


if __name__ == "__main__":
    main()
