import argparse, json
from pathlib import Path
from .schemas import BacktestRequest
from .market_data import fetch
from .backtester import run
from .analytics import summarize, critique
from .research_v4 import fingerprint
from .schemas import INTERVAL_MS
from .agent import research
from dotenv import load_dotenv


def main():
    load_dotenv()
    p = argparse.ArgumentParser()
    p.add_argument("request")
    p.add_argument("--research", action="store_true")
    p.add_argument("--ai", action="store_true")
    p.add_argument("--output")
    args = p.parse_args()
    req = BacktestRequest.model_validate_json(Path(args.request).read_text())
    if args.research:
        output = research(req, args.ai)
    else:
        candles = fetch(req.strategy.market, req.data)
        result = run(req.strategy, candles, req.settings)
        m = summarize(result, req.strategy.market.timeframe)
        output = {
            "data_source": req.data.source,
            "dataset": {
                "sha256": fingerprint(candles),
                "candles": len(candles),
                "start_ms": candles[0].timestamp,
                "end_ms_exclusive": candles[-1].timestamp
                + INTERVAL_MS[req.strategy.market.timeframe],
                "timeframe": req.strategy.market.timeframe,
            },
            "metrics": m,
            "diagnostics": critique(m),
            "engine_version": "1.0.3",
            "run_request": req.model_dump(mode="json", exclude={"data": {"candles"}})
            if req.data.source != "inline"
            else None,
            **result,
        }
    if args.output:
        Path(args.output).write_text(json.dumps(output, indent=2, allow_nan=False))
    print(
        json.dumps(
            output
            if args.research
            else {k: output[k] for k in ("data_source", "metrics", "diagnostics")},
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
