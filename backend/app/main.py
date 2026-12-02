"""Local research API; interactive OpenAPI UI at /docs."""

import os
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import Field
from dotenv import load_dotenv
from .schemas import StrictModel, Strategy, BacktestRequest
from .market_data import fetch
from .backtester import run
from .analytics import summarize, critique
from .agent import parse_strategy, research
import logging

logger = logging.getLogger("quantcritic.api")
load_dotenv()
app = FastAPI(
    title="QuantCritic AI — Research API",
    version="1.0.3",
    description="Deterministic crypto strategy backtesting and bounded AI criticism. No live orders.",
)


class ParseRequest(StrictModel):
    text: str = Field(min_length=5, max_length=8000)
    mode: str = Field(default="hybrid", pattern=r"^(hybrid|local|gemini)$")


class ResearchRequest(BacktestRequest):
    use_ai: bool = False


def guarded(fn):
    try:
        return fn()

    except httpx.HTTPError:
        logger.error("Exchange HTTP request failed")
        raise HTTPException(status_code=502, detail="Exchange request failed.")

    except RuntimeError as e:
        logger.error("Service error: %s", str(e))
        raise HTTPException(status_code=503, detail=str(e))

    except (ValueError, KeyError, TypeError) as e:
        logger.warning("Validation failed: %s", type(e).__name__)
        raise HTTPException(status_code=422, detail=str(e))

    except Exception as e:
        logger.error("Unexpected operation failure: %s", type(e).__name__)
        raise HTTPException(
            status_code=502, detail="Upstream or research operation failed."
        )


@app.get("/health")
def health():
    return {
        "status": "ok",
        "version": "1.0.3",
        "ai_configured": bool(
            os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_MODEL")
        ),
    }


@app.get("/api/strategy/schema")
def schema():
    return Strategy.model_json_schema()


@app.post("/api/strategy/validate")
def validate_strategy(strategy: Strategy):
    return {"valid": True, "strategy": strategy.model_dump(mode="json")}


@app.post("/api/strategy/parse")
def parse(req: ParseRequest):
    return guarded(lambda: parse_adaptive(req.text, parse_strategy, req.mode))


@app.post("/api/backtest")
def backtest(req: BacktestRequest):
    def work():
        candles = fetch(req.strategy.market, req.data)
        result = run(req.strategy, candles, req.settings)
        metrics = summarize(result, req.strategy.market.timeframe)
        return {
            "data_source": req.data.source,
            "synthetic": req.data.source == "demo",
            "candle_count": len(candles),
            "strategy": req.strategy.name,
            "metrics": metrics,
            "diagnostics": critique(metrics),
            **result,
        }

    return guarded(work)


@app.post("/api/research")
def research_endpoint(req: ResearchRequest):
    return guarded(lambda: research(req, req.use_ai))


# QuantCritic V0.4 advanced research (additive; legacy API unchanged)
from .research_v4 import ResearchOptions, research_v4


class AdvancedResearchRequest(BacktestRequest):
    use_ai: bool = False
    options: ResearchOptions = Field(default_factory=ResearchOptions)


@app.post("/api/research/advanced")
def advanced_research_endpoint(req: AdvancedResearchRequest):
    return guarded(
        lambda: research_v4(
            BacktestRequest(
                strategy=req.strategy, data=req.data, settings=req.settings
            ),
            req.use_ai,
            req.options,
        )
    )


# QuantCritic V0.5 visualization router
from .visual import router as visual_router

app.include_router(visual_router)

# QuantCritic V0.7 adaptive intelligence
from .intelligence import parse_adaptive, make_router

app.include_router(make_router(guarded))

# QuantCritic V0.9 evidence-first research analyst
from .research_api import make_research_router

app.include_router(make_research_router(guarded))
