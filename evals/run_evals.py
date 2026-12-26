"""Reproducible evals.

    python evals/extract_pack.py     # once: read every page with Azure (South India), cached in evals/cache
    python evals/run_evals.py        # seconds, no AI cost: merge + fraud + rules on the cached readings, before and after the change request
"""
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone

from offline import ROOT, load_pages, rules, run

FIELDS = ["patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"]


def norm(v) -> str:
    return re.sub(r"[^a-z0-9.]", "", str(int(v) if isinstance(v, float) and v == int(v) else v).lower())


def field_scores(rows: list[tuple[dict, dict]]) -> dict:
    """Exact match per field. Wrong value = one false positive and one false negative; missing = false negative."""
    out, all_tp, all_fp, all_fn = {}, 0, 0, 0
    for name in FIELDS:
        tp = fp = fn = 0
        for want, got in rows:
            f = got["fields"][name]
            value = f.get("inferred") or f["value"]
            if value is None:
                fn += 1
            elif norm(value) == norm(want[name]):
                tp += 1
            else:
                fp, fn = fp + 1, fn + 1
        out[name] = round(2 * tp / (2 * tp + fp + fn), 4)
        all_tp, all_fp, all_fn = all_tp + tp, all_fp + fp, all_fn + fn
    return {"per_field": out, "f1": round(2 * all_tp / (2 * all_tp + all_fp + all_fn), 4)}


def score(expected: dict, got: dict) -> dict:
    cases, errors = [], []
    for cid, want in expected.items():
        r = got[cid]["result"]
        errors.append(abs(r["payable_amount"] - want["payable_amount"]))
        cases.append({"claim_id": cid, "group": want.get("group", "gold"), "expected": want["payable_amount"], "got": r["payable_amount"], "expected_decision": want["decision"], "decision": r["decision"],
                      "expected_type": want["claim_type"], "claim_type": r["claim_type"], "flags": got[cid]["flags"], "working": want.get("working"),
                      "ok": r["payable_amount"] == want["payable_amount"] and r["decision"] == want["decision"] and r["claim_type"] == want["claim_type"]})
    n = len(cases)
    tp = sum(len(set(want["fraud_flags"]) & set(got[c]["flags"])) for c, want in expected.items())
    said, planted = sum(len(set(got[c]["flags"])) for c in expected), sum(len(want["fraud_flags"]) for want in expected.values())
    return {"claims": n, "payable_exact": sum(e == 0 for e in errors) / n, "payable_mean_error_inr": round(statistics.mean(errors), 2), "decision_accuracy": sum(c["decision"] == c["expected_decision"] for c in cases) / n,
            "claim_type_accuracy": sum(c["claim_type"] == c["expected_type"] for c in cases) / n, "fraud_precision": round(tp / said, 4) if said else 1.0, "fraud_recall": round(tp / planted, 4) if planted else 1.0,
            "fraud_planted": planted, "cases": cases}


def cost_and_latency(sets: list[tuple]) -> dict:
    claims = [load_pages(cache, c["claim_id"]) for index, cache in sets for c in index]
    pages = [p for c in claims for p in c]

    def pct(vals, q):
        return round(sorted(vals)[min(len(vals) - 1, int(len(vals) * q))] / 1000, 2)
    ai = [p["usage"]["ms"] for p in pages]
    return {"pages": len(pages), "cost_per_claim_inr": round(sum(p["usage"]["cost_inr"] for p in pages) / len(claims), 2),
            "seconds_per_page": {"azure_reading": {"p50": pct(ai, .5), "p95": pct(ai, .95)}}}


def main():
    policies = json.loads((ROOT / "evals/cache/policies.json").read_text())
    pack = json.loads((ROOT / "data/claims_index.json").read_text())
    change = json.loads((ROOT / "data/change_request_cases/index.json").read_text())
    specs = json.loads((ROOT / "evals/case_specs.json").read_text())
    gold = {g["claim_id"]: {**g, "claim_type": "inpatient", "fraud_flags": []} for g in json.loads((ROOT / "data/gold_set_20.json").read_text())}
    gold["CLM008"]["fraud_flags"], gold["CLM016"]["fraud_flags"] = ["total_mismatch"], ["impossible_dates"]
    cases = {s["claim_id"]: {**s["expected"], "group": s["group"], "working": s["working"], "patient_name": policies[s["policy_number"]]["member_name"], "admission_date": s["admission"],
                             "discharge_date": s["discharge"], "diagnosis": re.sub(r"\s*\([A-Z]\d.*\)", "", s["diagnosis"]), "total_billed": sum(a for _, a in s["lines"])} for s in specs}
    pack_cache, change_cache, network = ROOT / "evals/cache/pack", ROOT / "evals/cache/change", {c["claim_id"]: c["network"] for c in change}
    old, new = rules.RULESETS[0], None
    pack_old, pack_new = run(pack, pack_cache, policies, ruleset=old), run(pack, pack_cache, policies, ruleset=new)
    change_old, change_new = run(change, change_cache, policies, network, old), run(change, change_cache, policies, network, new)
    result = {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "models": sorted({p["usage"]["model"] for c in pack for p in load_pages(pack_cache, c["claim_id"])} | {"claims-gpt4o-in"}),
        "fields": {"gold": field_scores([(g, pack_new[c]) for c, g in gold.items()]), "change": field_scores([(g, change_new[c]) for c, g in cases.items()])},
        "gold": {"before": score(gold, pack_old), "after": score(gold, pack_new)}, "change": {"before": score(cases, change_old), "after": score(cases, change_new)},
        "gold_clause_match": sum(sorted(g["policy_clauses"]) == pack_new[c]["result"]["clauses"] for c, g in gold.items()) / len(gold),
        "pack_unchanged_by_release": sum(pack_old[c]["result"] == pack_new[c]["result"] for c in pack_new), "pack_claims": len(pack),
        "pack_flags": Counter(f for r in pack_new.values() for f in r["flags"]), **cost_and_latency([(pack, pack_cache), (change, change_cache)]),
    }
    (ROOT / "backend/copilot/eval_results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    for name in ("gold", "change"):
        for when in ("before", "after"):
            s = result[name][when]
            print(f"{name:7}{when:7} payable exact {s['payable_exact']:.0%}  mean error ₹{s['payable_mean_error_inr']:,}  decision {s['decision_accuracy']:.0%}  claim type {s['claim_type_accuracy']:.0%}  fraud P/R {s['fraud_precision']}/{s['fraud_recall']}")
    print("field F1", result["fields"]["gold"]["f1"], result["fields"]["change"]["f1"], "| clauses", result["gold_clause_match"], "| cost ₹", result["cost_per_claim_inr"], result["seconds_per_page"])
    print("pack claims with an identical result before and after:", result["pack_unchanged_by_release"], "of", len(pack))
    for name in ("gold", "change"):
        for c in result[name]["after"]["cases"]:
            if not c["ok"]:
                print("MISS", c)
    if "--check" in sys.argv and not all(c["ok"] for name in ("gold", "change") for c in result[name]["after"]["cases"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
