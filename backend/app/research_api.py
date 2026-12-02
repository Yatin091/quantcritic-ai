"""Research API, including bounded NDJSON progress for the local workspace."""

import json
import logging
from queue import Queue, Empty
from threading import Thread, BoundedSemaphore, Event
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import Field
from .schemas import BacktestRequest
from .research_v4 import ResearchOptions
from .research_analyst import research_v9

logger = logging.getLogger(__name__)
slots = BoundedSemaphore(2)


class AnalystRequest(BacktestRequest):
    use_ai: bool = True
    options: ResearchOptions = Field(default_factory=ResearchOptions)


def make_research_router(guarded):
    router = APIRouter()

    def work(req, progress=None):
        return guarded(
            lambda: research_v9(
                BacktestRequest(
                    strategy=req.strategy, data=req.data, settings=req.settings
                ),
                req.use_ai,
                req.options,
                progress,
            )
        )

    @router.post("/api/research/analyst")
    def analyst(req: AnalystRequest):
        return work(req)

    @router.post("/api/research/analyst/stream")
    def stream(req: AnalystRequest):
        if not slots.acquire(blocking=False):
            raise HTTPException(
                429, "Research capacity reached; retry after current runs complete."
            )
        queue = Queue()
        stopped = Event()

        def send(message):
            if stopped.is_set():
                raise RuntimeError("Research stream disconnected.")
            queue.put({"type": "progress", "message": message})

        def worker():
            try:
                result = work(req, send)
                queue.put({"type": "result", "result": result})
            except HTTPException as exc:
                queue.put({"type": "error", "message": str(exc.detail)})
            except Exception:
                logger.exception("Research stream failed")
                queue.put(
                    {
                        "type": "error",
                        "message": "Research failed; inspect backend logs.",
                    }
                )
            finally:
                slots.release()
                queue.put(None)

        try:
            Thread(target=worker, daemon=True).start()
        except Exception:
            slots.release()
            raise

        def events():
            try:
                while True:
                    try:
                        event = queue.get(timeout=10)
                    except Empty:
                        event = {"type": "heartbeat"}
                    if event is None:
                        break
                    yield (
                        json.dumps(
                            event,
                            default=_numpy_json_default,
                            allow_nan=False,
                            separators=(",", ":"),
                        )
                        + "\n"
                    )
            finally:
                stopped.set()

        return StreamingResponse(
            events(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    return router


def _numpy_json_default(value):
    """Convert NumPy values to native JSON-compatible Python types."""
    import numpy as np

    if isinstance(value, np.bool_):
        return bool(value)

    if isinstance(value, np.integer):
        return int(value)

    if isinstance(value, np.floating):
        return float(value)

    if isinstance(value, np.ndarray):
        return value.tolist()

    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")
