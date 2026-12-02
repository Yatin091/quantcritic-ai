"""Reproducible 20-case interpretation regression suite. Live provider is opt-in.
Fixture mode tests integration, NOT the AI's reasoning. No approval or market calls.
"""

from __future__ import annotations
import argparse, json, os, tempfile, math
from pathlib import Path
from .schemas import Strategy
from .intelligence import parse_adaptive
from .agent import parse_strategy, _draft_example

ROOT = Path(__file__).resolve().parent.parent


from .semantic_equivalence import fingerprint, signal_probe


def _path(d, p):
    for x in p.split("."):
        d = d[int(x)] if isinstance(d, list) else d[x]
    return d


def run_suite(live=False):
    cases = json.loads((ROOT / "benchmarks/interpretation_cases.json").read_text())
    rows = []
    previous = os.environ.get("QUANTCRITIC_MEMORY_DB")
    with tempfile.TemporaryDirectory(prefix="quantcritic-benchmark-") as temp:
        os.environ["QUANTCRITIC_MEMORY_DB"] = str(Path(temp) / "isolated.db")
        try:
            for case in cases:
                calls = 0
                expected = None
                if case.get("fixture"):
                    expected = json.loads(
                        (ROOT / "examples" / case["fixture"]).read_text()
                    )["strategy"]

                def provider(text):
                    nonlocal calls
                    calls += 1
                    if live:
                        return parse_strategy(text)
                    if expected is None:
                        raise AssertionError("Unexpected provider call")
                    # Mock only the model response, not adaptive routing or semantic checks.
                    from unittest.mock import patch

                    with patch(
                        "app.agent.ask_gemini", return_value=_draft_example(expected)
                    ):
                        return parse_strategy(text)

                row = {
                    "id": case["id"],
                    "category": case["category"],
                    "provider_mode": "live" if live else "fixture",
                    "passed": False,
                    "prompt": case["prompt"],
                    "expected_strategy": expected,
                    "expected_fields": case.get("expected", {}),
                }
                try:
                    r = parse_adaptive(case["prompt"], provider)
                    row.update(
                        status=r["status"],
                        source=r["intelligence"]["source"],
                        generated_strategy=r.get("strategy"),
                        questions=r.get("questions", []),
                        assumptions=r.get("assumptions", []),
                    )
                    if r["status"] != case["status"]:
                        raise AssertionError("Unexpected status")
                    if case["category"] == "local" and (
                        calls or row["source"] != "local_rules"
                    ):
                        raise AssertionError("Expected independent interpretation")
                    if case["category"] == "guardrail" and (
                        calls or r.get("strategy") is not None
                    ):
                        raise AssertionError("Expected local blocking without provider")
                    if r["strategy"] is not None:
                        for p, v in case.get("expected", {}).items():
                            actual = _path(r["strategy"], p)
                            if isinstance(v, (int, float)) and isinstance(
                                actual, (int, float)
                            ):
                                if not math.isclose(
                                    actual, v, rel_tol=1e-9, abs_tol=1e-9
                                ):
                                    raise AssertionError("Field mismatch: " + p)
                            elif actual != v:
                                raise AssertionError("Field mismatch: " + p)
                        if expected is not None:
                            equal = fingerprint(r["strategy"]) == fingerprint(expected)
                            row["equivalence"] = (
                                "canonical_match" if equal else "needs_adjudication"
                            )
                            if not equal:
                                row["signal_probe"] = signal_probe(
                                    expected, r["strategy"]
                                )
                                raise AssertionError(
                                    "Canonical rules differ; inspect full DSL and sampled signal differences. A sample match alone cannot establish equivalence."
                                )
                    row["passed"] = True
                except Exception as exc:
                    row["detail"] = str(exc)[:400]
                row["provider_routes"] = calls
                rows.append(row)
        finally:
            if previous is None:
                os.environ.pop("QUANTCRITIC_MEMORY_DB", None)
            else:
                os.environ["QUANTCRITIC_MEMORY_DB"] = previous
    groups = {}
    for row in rows:
        g = groups.setdefault(row["category"], {"passed": 0, "total": 0})
        g["total"] += 1
        g["passed"] += int(row["passed"])
    return {
        "mode": "live provider"
        if live
        else "offline regression with mocked provider responses",
        "groups": groups,
        "passed": sum(r["passed"] for r in rows),
        "total": len(rows),
        "rows": rows,
        "limitations": "Curated prompts, not an unbiased accuracy benchmark. Fixture results do not measure AI reasoning. Canonical normalization covers a restricted set of equivalent expressions. Remaining differences require adjudication; sampled signal agreement alone is not a pass. No user memory or candles are saved.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path)
    a = parser.parse_args()
    if a.live:
        from dotenv import load_dotenv

        load_dotenv()
        if not os.getenv("GEMINI_API_KEY") or not os.getenv("GEMINI_MODEL"):
            parser.error("--live requires GEMINI_API_KEY and GEMINI_MODEL")
    report = run_suite(a.live)
    raw = json.dumps(report, indent=2, ensure_ascii=False)
    print(raw)
    if a.output:
        a.output.write_text(raw + "\n")
    raise SystemExit(0 if report["passed"] == report["total"] else 1)


if __name__ == "__main__":
    main()
