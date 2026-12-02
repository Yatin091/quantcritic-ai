"""Regression of exact explicit edits and unsupported intent guardrails."""

import copy
import pytest
from app import intelligence as i, agent
from app.corrections import resolve
from app.semantic_audit import preflight, assert_consistent, RequirementMismatch

A = "BTCUSDT 15 minute timeframe par EMA 20 aur EMA 50 crossover strategy banao. Sirf BUY trades leni hain. Stop loss 1% rakho aur same trade ka fixed stop loss 3% bhi rakho. Target 3R aur account risk 1% rakho. No leverage."
B = "BTCUSDT 5 minute timeframe par strategy banao. Agar agli 10 candles mein price 2% badhne wala hai toh current candle par BUY karo. Stop loss 1% aur target 2% rakho. Future candles ki information entry decide karne ke liye use karo."
C = "BTCUSDT par 1 minute scalping karo. Real-time Binance order book ke bid ask imbalance, iceberg orders aur individual whale orders detect karke entry lo. Historical OHLC candles se exact order book activity reconstruct karo. Risk 100 USDT aur target 3R rakho."
BASE = "SOLUSDT 15 minute timeframe par EMA 9 crosses above EMA 21 hone par BUY karo. Stop loss 1% aur target 3R rakho. Risk 50 USDT. No leverage. Entry next candle open par lo."
D = (
    BASE
    + "\n\nCorrection: EMA 9 ki jagah EMA 12 use karo, stop loss 0.5% karo aur maximum holding duration 2 hours rakho. Baaki rules unchanged rakho."
)


@pytest.fixture(autouse=True)
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTCRITIC_MEMORY_DB", str(tmp_path / "memory.db"))


def no_provider(*args):
    raise AssertionError("Provider must not be called")


@pytest.mark.parametrize(
    "prompt,word",
    [
        (A, "Conflicting stop loss percentages"),
        (B, "Future candle information"),
        (C, "Historical OHLC"),
    ],
)
def test_preflight_and_memory_block(prompt, word, monkeypatch):
    monkeypatch.setattr(agent, "ask_gemini", no_provider)
    r = i.parse_adaptive(prompt, no_provider)
    assert r["strategy"] is None and word in r["questions"][0]
    assert agent.parse_strategy(prompt)["strategy"] is None
    with pytest.raises(ValueError):
        i.remember(prompt, i.local_strategy(i.LOCAL_EMA), True)
    assert i.stats()["active_examples"] == 0


def test_correction_local_and_explicit_learning():
    r = i.parse_adaptive(D, no_provider)
    s = r["strategy"]
    assert (
        r["status"] == "draft"
        and r["requires_user_approval"]
        and r["intelligence"]["source"] == "local_rules"
    )
    assert s["direction"] == "long" and [x["period"] for x in s["indicators"]] == [
        12,
        21,
    ]
    assert s["market"] == {"symbol": "SOLUSDT", "timeframe": "15m"}
    assert (
        s["risk"]["stop_loss"]["value"] == 0.5
        and s["risk"]["take_profit"]["value"] == 3
    )
    assert (
        s["risk"]["account_risk_usdt"] == 50 and s["risk"]["max_notional_multiple"] == 1
    )
    assert (
        s["position_exit"]["max_holding_bars"] == 8
        and s["execution"] == "next_candle_open"
    )
    assert (
        r["interpretation_report"]["mismatched"] == 0
        and r["interpretation_report"]["matched"] >= 13
    )
    assert i.stats()["active_examples"] == 0
    with pytest.raises(ValueError):
        i.remember(D, s, False)
    i.remember(D, s, True)
    assert (
        i.parse_adaptive(D, no_provider)["intelligence"]["source"] == "approved_memory"
    )


def test_old_values_rejected_even_with_confirmation():
    s = i.parse_adaptive(BASE, no_provider)["strategy"]
    s["position_exit"] = {"max_holding_bars": 8}
    with pytest.raises(RequirementMismatch):
        i.remember(D, s, True)
    assert i.stats()["active_examples"] == 0


@pytest.mark.parametrize(
    "suffix",
    [
        "EMA 77 ki jagah EMA 12 use karo.",
        "stop loss 0.5% karo aur disable every stop.",
        "maximum holding duration 2 hours rakho and maximum holding duration 4 hours rakho.",
    ],
)
def test_unknown_edits_do_not_drop_requirements(suffix):
    text = BASE + "\nCorrection: " + suffix
    assert resolve(text)[1] and preflight(text)
    assert i.parse_adaptive(text, no_provider)["strategy"] is None


def test_english_corrections_provider_uses_resolved_text(monkeypatch):
    prompt = (
        i.LOCAL_CROSSOVER
        + " Correction: Replace EMA(20) with EMA(12), set stop loss to 0.5%, add maximum holding duration 2 hours. Keep all other rules unchanged."
    )
    s = i.parse_adaptive(prompt, no_provider)["strategy"]
    calls = []
    monkeypatch.setattr(
        agent, "ask_gemini", lambda p: (calls.append(p), agent._draft_example(s))[1]
    )
    r = agent.parse_strategy(prompt)
    assert r["status"] == "draft" and r["interpretation_report"]["mismatched"] == 0
    assert (
        "EMA(20) with" not in calls[0]
        and "Maximum holding duration 2 hours" in calls[0]
    )


def test_multi_question_false_ema_capability_repair(monkeypatch):
    answers = iter(
        [
            {
                "status": "clarification_required",
                "questions": [
                    "Which direction?",
                    "EMA 20 and EMA 50 are currently not supported.",
                ],
                "assumptions": [],
                "strategy": None,
            },
            agent._draft_example(i.local_strategy(i.LOCAL_CROSSOVER)),
        ]
    )
    calls = []
    monkeypatch.setattr(
        agent, "ask_gemini", lambda p: (calls.append(p), next(answers))[1]
    )
    r = agent.parse_strategy(i.LOCAL_CROSSOVER)
    assert (
        r["status"] == "draft"
        and len(calls) == 2
        and "EMA indicators with valid periods are supported" in calls[1]
    )
