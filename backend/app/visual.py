"""Bounded visualization response. All market data remains in memory."""

from fastapi import APIRouter, HTTPException
import httpx
from .schemas import BacktestRequest, INTERVAL_MS
from .market_data import fetch
from .backtester import run
from .analytics import summarize, critique
from .research_v4 import fingerprint
from .trade_evidence import native_evidence
from .visual_annotations import build_annotations

router = APIRouter()


def candle_preview(candles, limit=2400):
    stride = max(1, (len(candles) + limit - 1) // limit)
    rows = []
    for i in range(0, len(candles), stride):
        chunk = candles[i : i + stride]
        rows.append(
            dict(
                timestamp=chunk[0].timestamp,
                open=chunk[0].open,
                high=max(c.high for c in chunk),
                low=min(c.low for c in chunk),
                close=chunk[-1].close,
                volume=sum(c.volume for c in chunk),
            )
        )
    return rows, stride


def equity_preview(equity, initial, limit=1800):
    # Compute drawdown from the full series before reducing points for transport.
    peak = initial
    points = []
    for row in equity:
        peak = max(peak, row["equity"])
        points.append({**row, "drawdown_pct": 100 * (1 - row["equity"] / peak)})
    if len(points) <= limit:
        return points
    stride = max(1, (len(points) + ((limit - 2) // 4) - 1) // ((limit - 2) // 4))
    result = {0: points[0], len(points) - 1: points[-1]}
    for start in range(0, len(points), stride):
        indices = range(start, min(start + stride, len(points)))
        for idx in (
            min(indices, key=lambda i: points[i]["equity"]),
            max(indices, key=lambda i: points[i]["equity"]),
            max(indices, key=lambda i: points[i]["drawdown_pct"]),
        ):
            result[idx] = points[idx]
    return [result[i] for i in sorted(result)]


@router.post("/api/backtest/visual")
def visual_backtest(req: BacktestRequest):
    try:
        candles = fetch(req.strategy.market, req.data)
        result = run(req.strategy, candles, req.settings, visual_features=True)
        evidence = native_evidence(
            candles, result["trades"], timeframe=req.strategy.market.timeframe
        )
        evidence.update(
            build_annotations(
                req.strategy,
                candles,
                result["trades"],
                evidence,
                result.get("_visual_features", {}),
            )
        )
        metrics = summarize(result, req.strategy.market.timeframe)
        chart, stride = candle_preview(candles)
        return {
            "data_source": req.data.source,
            "synthetic": req.data.source == "demo",
            "strategy": req.strategy.name,
            "candle_count": len(candles),
            "dataset": {
                "candles": len(candles),
                "start_ms": candles[0].timestamp,
                "end_ms_exclusive": candles[-1].timestamp
                + INTERVAL_MS[req.strategy.market.timeframe],
                "timeframe": req.strategy.market.timeframe,
                "sha256": fingerprint(candles),
            },
            "metrics": metrics,
            "diagnostics": critique(metrics),
            "trades": result["trades"],
            "run_request": req.model_dump(mode="json", exclude={"data": {"candles"}})
            if req.data.source != "inline"
            else None,
            "engine_version": "1.0.3",
            **{
                k: result[k]
                for k in (
                    "instrument",
                    "schedule_stats",
                    "execution_warning",
                    "distance_point_size",
                    "signal_diagnostics",
                )
                if k in result
            },
            "initial_capital": result["initial_capital"],
            "final_capital": result["final_capital"],
            "equity": equity_preview(result["equity"], result["initial_capital"]),
            "trade_evidence": evidence,
            "chart": {
                "native_tail": [c.model_dump(mode="json") for c in candles[-2400:]],
                "candles": chart,
                "stride": stride,
                "execution_timeframe": req.strategy.market.timeframe,
                "note": "Display candles may combine consecutive execution bars; markers snap to display buckets. Trade timestamps and fills are exact engine outputs.",
            },
        }
    except httpx.HTTPError as e:
        raise HTTPException(
            502, "Exchange request failed; verify endpoint access and retry."
        ) from e
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
