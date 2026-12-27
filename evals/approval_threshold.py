"""How the client's gold labels separate Approve from Pay part. Reads the gold file and the cached readings; changes nothing.

    python evals/approval_threshold.py
"""
import json
from decimal import Decimal
from pathlib import Path

from offline import ROOT, run

GOLD = json.loads((ROOT / "data/gold_set_20.json").read_text())
OUT = ROOT / "evals/reports/approval_threshold.json"


def label_rules():
    """Candidate explanations, each judged only on the gold billed and payable numbers and the cited clauses."""
    return {
        "share >= 95% (current default)": lambda g: g["payable_amount"] >= 0.95 * g["total_billed"],
        "pay in full only (brief wording)": lambda g: g["payable_amount"] >= g["total_billed"],
        "only non-payable items deducted (clause 5.1 alone)": lambda g: g["policy_clauses"] == ["5.1"],
    }


def main():
    paying = [g for g in GOLD if g["decision"] in ("approve", "partial")]
    rows = [{"claim_id": g["claim_id"], "label": g["decision"], "billed": g["total_billed"], "payable": g["payable_amount"],
             "share": round(g["payable_amount"] / g["total_billed"], 4), "clauses": g["policy_clauses"]} for g in paying]
    approves = [r["share"] for r in rows if r["label"] == "approve"]
    partials = [r["share"] for r in rows if r["label"] == "partial"]
    candidates = {}
    for name, says_approve in label_rules().items():
        wrong = [g["claim_id"] for g in paying if says_approve(g) != (g["decision"] == "approve")]
        candidates[name] = {"correct": len(paying) - len(wrong), "of": len(paying), "wrong": wrong}
    index = json.loads((ROOT / "data/claims_index.json").read_text())
    gold_ids = {g["claim_id"]: g for g in GOLD}
    engine = {}
    for share in ("0.95", "1"):
        got = run([c for c in index if c["claim_id"] in gold_ids], ROOT / "evals/cache/pack", json.loads((ROOT / "evals/cache/policies.json").read_text()),
                  {c["claim_id"]: c.get("network") for c in index}, approve_ratio=Decimal(share))
        right = sum(got[c]["result"]["decision"] == gold_ids[c]["decision"] for c in got)
        engine[f"engine with share {share}"] = {"decision_correct": right, "of": len(got),
                                                "payable_changed": any(got[c]["result"]["payable_amount"] != gold_ids[c]["payable_amount"] for c in got)}
    report = {"gold_rows": rows, "lowest_approve_share": min(approves), "highest_partial_share": max(partials),
              "threshold_range_consistent_with_gold": [max(partials), min(approves)], "label_rules": candidates, "engine": engine,
              "finding": "Gold approves run from {:.2%} to {:.2%} of the bill and partials top out at {:.2%}. Any share in that gap explains every label; "
                         "pay-in-full misses {} gold approvals; non-payable-only misses {}.".format(min(approves), max(approves), max(partials),
                                                                                                 len(candidates["pay in full only (brief wording)"]["wrong"]),
                                                                                                 len(candidates["only non-payable items deducted (clause 5.1 alone)"]["wrong"]))}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1))
    print(report["finding"])
    for name, c in {**candidates, **engine}.items():
        print(f"  {name}: {c}")


if __name__ == "__main__":
    main()
