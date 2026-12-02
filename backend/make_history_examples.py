import argparse, json
from datetime import date
from pathlib import Path
from app.history import ms
from app.schemas import BacktestRequest, INTERVAL_MS

p = argparse.ArgumentParser()
p.add_argument("--start", type=date.fromisoformat, default=date(2024, 11, 25))
p.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 25))
a = p.parse_args()
for name in ("ema", "price_action"):
    req = json.loads(Path(f"examples/{name}.json").read_text())
    step = INTERVAL_MS[req["strategy"]["market"]["timeframe"]]
    count = (ms(a.end) - ms(a.start)) // step
    req["data"] = {
        "source": "binance_cache",
        "start_ms": ms(a.start),
        "end_ms": ms(a.end),
        "count": count,
    }
    BacktestRequest.model_validate(req)
    path = Path(f"examples/{name}_2y.json")
    path.write_text(json.dumps(req, indent=2) + "\n")
    print(f"{path}: {count} candles")
