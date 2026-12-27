"""Holdout of 44 hand-worked claims at the facts level (rules engine only, no reading). The first run is kept as-is in evals/reports/holdout_first_run.json.

    python evals/holdout_rules.py [--check]
"""
import json
import subprocess
import sys
from collections import Counter
from datetime import date

from offline import ROOT, rules

CASES = json.loads((ROOT / "data/holdout_rules/cases.json").read_text())["cases"]
OUT, FIRST = ROOT / "evals/reports/holdout_rules.json", ROOT / "evals/reports/holdout_first_run.json"


def main():
    rows, confusion = [], Counter()
    for c in CASES:
        r = rules.adjudicate(c["facts"], c["policy"])
        want = c["expected"]
        got = {k: r[k] for k in ("decision", "payable_amount", "claim_type", "rules_version")}
        confusion[(want["decision"], got["decision"])] += 1
        rows.append({"id": c["id"], "group": c["group"], "want": want, "got": got, "ok": got == want, "queries": r["queries"]})
    errors = [abs(x["want"]["payable_amount"] - x["got"]["payable_amount"]) for x in rows]
    unsafe = sum(1 for x in rows if x["got"]["decision"] in ("approve", "partial") and x["got"] != x["want"])
    report = {"ran": date.today().isoformat(), "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
              + ("+uncommitted" if subprocess.run(["git", "status", "--porcelain", "backend", "evals"], capture_output=True, text=True, cwd=ROOT).stdout.strip() else ""),
              "mode": "rules-only holdout (facts given, no reading)", "cases": len(rows), "all_ok": sum(x["ok"] for x in rows),
              "payable_exact": sum(e == 0 for e in errors) / len(rows), "payable_mean_error_inr": sum(errors) / len(rows), "payable_max_error_inr": max(errors),
              "decision_accuracy": sum(x["want"]["decision"] == x["got"]["decision"] for x in rows) / len(rows),
              "claim_type_accuracy": sum(x["want"]["claim_type"] == x["got"]["claim_type"] for x in rows) / len(rows),
              "rules_version_accuracy": sum(x["want"]["rules_version"] == x["got"]["rules_version"] for x in rows) / len(rows),
              "query_rate": sum(x["got"]["decision"] == "query" for x in rows) / len(rows), "wrong_payment_recommendations": unsafe,
              "decision_confusion": {f"{a}->{b}": n for (a, b), n in sorted(confusion.items())}, "by_group": {},
              "misses": [x for x in rows if not x["ok"]]}
    for g in sorted({x["group"] for x in rows}):
        mine = [x for x in rows if x["group"] == g]
        report["by_group"][g] = f"{sum(x['ok'] for x in mine)}/{len(mine)}"
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1))
    if not FIRST.exists():
        FIRST.write_text(json.dumps(report, indent=1))
    print(f"holdout {report['all_ok']}/{report['cases']} fully right | payable exact {report['payable_exact']:.0%} | decision {report['decision_accuracy']:.0%} | "
          f"type {report['claim_type_accuracy']:.0%} | groups {report['by_group']}")
    for m in report["misses"]:
        print("MISS", m["id"], "want", m["want"], "got", m["got"], m["queries"][:1])
    if "--check" in sys.argv and report["misses"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
