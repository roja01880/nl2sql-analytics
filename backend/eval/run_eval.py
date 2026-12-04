"""
Evaluation harness for the NL2SQL app.

Run from the backend folder:
    python eval/run_eval.py              # all questions
    python eval/run_eval.py --limit 5    # quick smoke test

How scoring works
- For each answerable question, the expected SQL and the app's SQL are both run
  on the database and their RESULTS are compared (not the SQL text).
- "exact":         same rows (column order and float rounding are ignored)
- "extra_columns": same rows, but the app returned additional columns
- "wrong":         different rows
- "error":         the app failed (LLM error, SQL failed after retries, ...)
- Questions marked "decline" pass if the app refuses them.
"""
import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)  # so data/chinook.db resolves

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from fastapi import HTTPException  # noqa: E402
from app.main import ask, Question  # noqa: E402
from app.db import SQL_DIALECT  # noqa: E402
from app.validator import validate_sql  # noqa: E402
from app.executor import run_query  # noqa: E402

QUESTIONS_FILE = os.path.join(HERE, "questions.json")
RESULTS_FILE = os.path.join(HERE, "results.json")
PAUSE_SECONDS = 1.0  # small pause between questions to be gentle on rate limits


def norm(v):
    if isinstance(v, float):
        v = round(v, 2)
        if v.is_integer():
            v = int(v)
    if isinstance(v, str) and v.isdigit():
        v = int(v)
    return v


def norm_rows(rows):
    return [tuple(norm(v) for v in r) for r in rows]


def row_key(row):
    return tuple(sorted(repr(v) for v in row))


def is_exact(actual, expected):
    return Counter(map(row_key, actual)) == Counter(map(row_key, expected))


def contains_expected(actual, expected):
    """True if every expected row appears inside a distinct actual row (extra columns allowed)."""
    if len(actual) != len(expected):
        return False
    pool = [Counter(map(repr, r)) for r in actual]
    for e in expected:
        need = Counter(map(repr, e))
        for i, p in enumerate(pool):
            if p is not None and not (need - p):
                pool[i] = None
                break
        else:
            return False
    return True


def expected_rows(sql):
    _, rows = run_query(validate_sql(sql, dialect=SQL_DIALECT))
    return norm_rows(rows)


def evaluate(item):
    rec = {"id": item["id"], "category": item["category"], "question": item["question"]}
    start = time.time()
    declining = item.get("expect") == "decline"

    exp = None
    if not declining:
        try:
            exp = expected_rows(item["expected_sql"])
        except Exception as e:
            rec.update(status="bad_expected", detail=f"expected_sql failed: {e}")
            return rec

    try:
        res = ask(Question(question=item["question"]))
        rec["sql"] = res["sql"]
        rec["retries"] = res.get("retries", 0)
        if declining:
            rec["status"] = "answered"  # should have been declined
        else:
            actual = norm_rows(res["rows"])
            if is_exact(actual, exp):
                rec["status"] = "exact"
            elif contains_expected(actual, exp):
                rec["status"] = "extra_columns"
            else:
                rec["status"] = "wrong"
                rec["expected_sql"] = item["expected_sql"]
    except HTTPException as e:
        detail = str(e.detail)
        rec["detail"] = detail
        if declining and e.status_code == 400 and not detail.startswith("SQL failed"):
            rec["status"] = "declined"
        else:
            rec["status"] = "error"
    except Exception as e:
        rec["status"] = "error"
        rec["detail"] = str(e)

    rec["seconds"] = round(time.time() - start, 1)
    return rec


def pct(n, d):
    return f"{100 * n / d:.1f}%" if d else "n/a"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="only run the first N questions")
    args = parser.parse_args()

    with open(QUESTIONS_FILE, encoding="utf-8") as f:
        items = json.load(f)
    if args.limit:
        items = items[: args.limit]

    results = []
    for i, item in enumerate(items, 1):
        rec = evaluate(item)
        results.append(rec)
        mark = {"exact": "PASS", "extra_columns": "PASS+", "declined": "PASS"}.get(rec["status"], "FAIL")
        print(f"[{i:>2}/{len(items)}] {mark:<5} {rec['status']:<13} {item['question']}")
        time.sleep(PAUSE_SECONDS)

    scored = [r for r in results if r["status"] != "bad_expected"]
    strict = sum(r["status"] in ("exact", "declined") for r in scored)
    lenient = strict + sum(r["status"] == "extra_columns" for r in scored)
    retries = [r.get("retries", 0) for r in scored if "retries" in r]

    print("\n" + "=" * 60)
    print(f"Questions scored:            {len(scored)}")
    print(f"Accuracy (strict):           {strict}/{len(scored)} = {pct(strict, len(scored))}")
    print(f"Accuracy (extra cols ok):    {lenient}/{len(scored)} = {pct(lenient, len(scored))}")
    if retries:
        print(f"Average retries per answer:  {sum(retries) / len(retries):.2f}  (answers needing a retry: {sum(1 for r in retries if r > 0)})")
    print("\nBy category (extra columns ok):")
    for cat in sorted({r["category"] for r in scored}):
        sub = [r for r in scored if r["category"] == cat]
        ok = sum(r["status"] in ("exact", "extra_columns", "declined") for r in sub)
        print(f"  {cat:<8} {ok}/{len(sub)} = {pct(ok, len(sub))}")

    bad = [r for r in results if r["status"] == "bad_expected"]
    if bad:
        print("\nWARNING: these questions have broken expected_sql and were not scored:")
        for r in bad:
            print(f"  #{r['id']} {r['question']} -> {r['detail']}")

    fails = [r for r in scored if r["status"] in ("wrong", "error", "answered")]
    if fails:
        print("\nFailures to look at:")
        for r in fails:
            print(f"\n#{r['id']} [{r['status']}] {r['question']}")
            if r.get("sql"):
                print(f"  app SQL:      {r['sql']}")
            if r.get("expected_sql"):
                print(f"  expected SQL: {r['expected_sql']}")
            if r.get("detail"):
                print(f"  detail:       {r['detail'][:300]}")

    summary = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "model": os.getenv("GEMINI_MODEL"),
        "scored": len(scored),
        "strict_correct": strict,
        "lenient_correct": lenient,
        "strict_accuracy": round(strict / len(scored), 3) if scored else None,
        "lenient_accuracy": round(lenient / len(scored), 3) if scored else None,
    }
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, indent=2, ensure_ascii=False)
    print(f"\nSaved details to {os.path.relpath(RESULTS_FILE, BACKEND)}")


if __name__ == "__main__":
    main()
