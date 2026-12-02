from datetime import datetime, timezone
import pytest
from app.schemas import Schedule, Strategy, Candle
from app.flexible import flexible_strategy
from app.semantic_audit import preflight, audit
from app.backtester import run
from app.execution_audit import audit_ledger
from app.market_audit import audit_market
from test_profit_lock_v099 import BASE, LOCK, ST
from test_scheduled_v098 import STEP, request

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
PROMPT = BASE + LOCK + "\n dont trade on Saturday,Sunday only on week days"
START = int(datetime(2024, 11, 25, tzinfo=timezone.utc).timestamp() * 1000)
DAY = 86400000


def s(text=PROMPT):
    return Strategy.model_validate(flexible_strategy(text))


def candles(n, make):
    return [
        Candle(timestamp=START + i * STEP, open=o, high=h, low=l, close=c, volume=1)
        for i in range(n)
        for o, h, l, c in [make(i)]
    ]


def normal(i):
    if i % 288 == 0:
        return (88000, 88010, 88000, 88010)
    if i % 288 == 1:
        return (88010, 88020, 87790, 87900)
    return (88000, 88000, 88000, 88000)


@pytest.mark.parametrize(
    "phrase",
    [
        "dont trade on Saturday,Sunday only on week days",
        "Trade only on weekdays (UTC).",
        "Do not trade on weekends.",
        "Trade only on Monday, Tuesday, Wednesday, Thursday, Friday UTC.",
    ],
)
def test_parse_weekday(phrase):
    p = BASE + LOCK + "\n" + phrase
    st = s(p)
    assert st.schedule.allowed_weekdays == DAYS
    assert not preflight(p)
    assert not any(x["status"] == "mismatch" for x in audit(p, st)["checks"])
    d = st.model_dump()
    d["schedule"]["allowed_weekdays"] = None
    assert any(x["status"] == "mismatch" for x in audit(p, d)["checks"])


def test_week_entry_and_default_and_audits():
    cs = candles(7 * 288, normal)
    st = s()
    r = run(st, cs, ST)
    assert len(r["trades"]) == 5 and r["schedule_stats"]["weekday_excluded"] == 2
    assert [
        datetime.fromtimestamp(t["entry_timestamp"] / 1000, timezone.utc).weekday()
        for t in r["trades"]
    ] == list(range(5))
    assert audit_ledger(request(st, cs, ST), r)["status"] == "PASS"
    assert audit_market(request(st, cs, ST), r, cs)["failed"] == 0
    full = run(s(BASE + LOCK), cs, ST)
    assert len(full["trades"]) == 7 and "weekday_excluded" not in full["schedule_stats"]
    a = audit_ledger(request(st, cs, ST), full)
    assert a["status"] == "FAIL" and any(
        x["check"] == "Allowed UTC entry weekday" for x in a["first_100_issues"]
    )
    assert audit_market(request(st, cs, ST), full, cs)["failed"] >= 2


def test_friday_trade_managed_saturday():
    def make(i):
        if i == 4 * 288:
            return (87990, 88000, 87990, 88000)
        if i == 5 * 288:
            return (88000, 88600, 87990, 88500)
        if i == 5 * 288 + 1:
            return (88500, 88520, 88190, 88200)
        return (88000, 88000, 88000, 88000)

    r = run(s(), candles(6 * 288, make), ST)
    (t,) = r["trades"]
    assert t["entry_timestamp"] == START + 4 * DAY + STEP
    assert t["exit_timestamp"] == START + 5 * DAY + STEP and t["exit"] == 88200
    assert t["stop_history"][1]["reason"] == "profit_lock"
    assert r["schedule_stats"]["weekday_excluded"] == 1


def test_rollover_uses_actual_entry_day():
    def make(i):
        if i % 288 == 287:
            return (87990, 88000, 87990, 88000)
        if i % 288 == 0:
            return (88000, 88000, 87790, 87900)
        return (88000, 88000, 88000, 88000)

    st = s(PROMPT.replace("00:00", "23:55"))
    cs = candles(7 * 288 + 1, make)
    r = run(st, cs, ST)
    assert [
        datetime.fromtimestamp(t["entry_timestamp"] / 1000, timezone.utc).weekday()
        for t in r["trades"]
    ] == [1, 2, 3, 4, 0]
    assert r["schedule_stats"]["weekday_excluded"] == 2


def test_validation_and_conflict():
    for days in [[], ["foo"], ["monday", "monday"]]:
        with pytest.raises(ValueError):
            Schedule(candle_open_time="00:00", allowed_weekdays=days)
    assert Schedule(
        candle_open_time="00:00", allowed_weekdays=["friday", "monday"]
    ).allowed_weekdays == ["monday", "friday"]
    assert preflight(PROMPT + "\nTrade only on Sunday.")
    assert not preflight("Trade BTCUSDT on 5m. Trade only on weekdays.")
    assert any(x["status"] == "mismatch" for x in audit(BASE + LOCK, s())["checks"])


def test_adaptive_no_provider(tmp_path, monkeypatch):
    from app.intelligence import parse_adaptive

    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "mem.db"))

    def forbidden(_):
        raise AssertionError("provider must not be called")

    r = parse_adaptive(PROMPT, forbidden)
    assert (
        r["status"] == "draft" and r["strategy"]["schedule"]["allowed_weekdays"] == DAYS
    )
    assert r["strategy"]["risk"]["exit_management"]["stop_locks"][0]["lock_r"] == 1
