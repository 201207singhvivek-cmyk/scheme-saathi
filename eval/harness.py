"""Score the pipeline against the golden set.

    python eval/harness.py                # offline stub, no key needed
    GEMINI_API_KEY=... python eval/harness.py --real

What it reports
  doc recall      share of the documents a human expects that were extracted
  doc precision   share of the VERIFIED documents that a human expects
                  (the gap between recall and precision is what the gates remove)
  deadline hit    cases where the deadline matched exactly
  traps caught    cases where the output was correctly not marked "ready"

Replace golden.jsonl with real notices you have collected. Six cases is a
starter set, not an evaluation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config, verifier  # noqa: E402
from app.gemini_client import GeminiProcessor, MockProcessor  # noqa: E402


def load_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def norm(text: str) -> str:
    return verifier.normalize(text)


def score_case(case: dict, processor) -> dict:
    extraction = processor.extract(text=case["text"], data=None, mime=None, language=case.get("language", "en"))
    report = verifier.verify(extraction, processor)
    verified_docs = [c.value for c in report.checks if c.claim_id.startswith("document") and c.status == "verified"]

    expected = [norm(d) for d in case["expect"].get("documents", [])]
    extracted = [norm(d.name) for d in extraction.documents]

    recall = 1.0
    if expected:
        hits = sum(1 for e in expected if any(e in x or x in e for x in extracted))
        recall = hits / len(expected)

    precision = 1.0
    if verified_docs:
        good = sum(1 for v in verified_docs if any(norm(v) in e or e in norm(v) for e in expected))
        precision = good / len(verified_docs)

    deadline_hit = None
    want = case["expect"].get("deadline")
    if want:
        deadline_hit = extraction.deadline == want

    trap = bool(case["expect"].get("should_flag"))
    trap_caught = (report.decision != "ready") if trap else None

    return {
        "id": case["id"],
        "recall": recall,
        "precision": precision,
        "deadline_hit": deadline_hit,
        "trap_caught": trap_caught,
        "decision": report.decision,
        "flagged": report.counts["unsupported"] + report.counts["contradicted"] + report.counts["rule_failed"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", help="use the Gemini API instead of the stub")
    parser.add_argument("--golden", default=str(ROOT / "eval" / "golden.jsonl"))
    args = parser.parse_args()

    if args.real:
        key = config.api_key()
        if not key:
            print("GEMINI_API_KEY is not set; refusing to pretend. Run without --real for the stub.")
            return 2
        processor = GeminiProcessor(key)
        engine = config.GEMINI_MODEL
    else:
        processor = MockProcessor()
        engine = "offline stub"

    cases = load_cases(Path(args.golden))
    rows = [score_case(c, processor) for c in cases]

    print(f"\nEngine: {engine}   cases: {len(rows)}\n")
    header = f"{'case':<22}{'recall':>8}{'precision':>11}{'deadline':>10}{'flagged':>9}  decision"
    print(header)
    print("-" * len(header))
    for r in rows:
        deadline = "n/a" if r["deadline_hit"] is None else ("hit" if r["deadline_hit"] else "MISS")
        print(f"{r['id']:<22}{r['recall']:>8.2f}{r['precision']:>11.2f}{deadline:>10}{r['flagged']:>9}  {r['decision']}")

    recall = sum(r["recall"] for r in rows) / len(rows)
    precision = sum(r["precision"] for r in rows) / len(rows)
    traps = [r for r in rows if r["trap_caught"] is not None]
    caught = sum(1 for r in traps if r["trap_caught"])
    deadlines = [r for r in rows if r["deadline_hit"] is not None]
    dhits = sum(1 for r in deadlines if r["deadline_hit"])

    print("-" * len(header))
    print(f"mean document recall   {recall:.2f}")
    print(f"mean document precision {precision:.2f}   (verified documents only)")
    if deadlines:
        print(f"deadline exact match   {dhits}/{len(deadlines)}")
    if traps:
        print(f"traps caught           {caught}/{len(traps)}")
    print(f"mean flagged claims    {sum(r['flagged'] for r in rows) / len(rows):.1f} per case\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
