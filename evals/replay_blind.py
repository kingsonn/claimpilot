"""Cached replay of the five blind layout sets: the stored page readings go through today's merge, fraud and rules code. No AI calls.

    python evals/replay_blind.py [--out evals/reports/cached_blind.json]

These sets were used for fixes after their first run, so this is a regression check, not a blind score. First-run scores stay in evals/cache/*first_run.txt.
"""
import json
import sys
from pathlib import Path

from offline import ROOT, assemble, fraud, rules
from run_evals import field_scores, score

SETS = ["blind_cases", "blind_cases_2", "blind_cases_3", "blind_cases_4", "blind_cases_5"]


def replay(name: str) -> dict:
    from copilot.pipeline import _ask_officer
    folder, policies = ROOT / "data" / name, json.loads((ROOT / "evals/cache/policies.json").read_text())
    index, truth = json.loads((folder / "index.json").read_text()), json.loads((folder / "expected.json").read_text())
    reads, got, seen = json.loads((ROOT / f"evals/cache/{name}.json").read_text()), {}, []
    for c in index:
        cid, policy = c["claim_id"], policies[c["policy_number"]]
        rows = reads[cid]
        record = assemble.assemble(rows)
        flags = [s["flag"] for s in fraud.detect(record, rows, policy, [s for s in seen if any(assemble.same_bill(s, b) for b in record["bills"])])[0]]
        result = rules.adjudicate(assemble.facts(record, c["network"]), policy)
        _ask_officer(result, record, rows, {})
        result["decision"] = "query" if flags else result["decision"]
        seen += [{"claim_id": cid, **(assemble.index_row(b) if hasattr(assemble, "index_row") else {k: b[k] for k in ("bill_number", "bill_key", "fingerprint")})} for b in record["bills"]]
        got[cid] = {"result": result, "flags": flags, "fields": record["fields"]}
    s = score(truth, got)
    out = {k: s[k] for k in ("claims", "payable_exact", "payable_mean_error_inr", "decision_accuracy", "claim_type_accuracy", "fraud_precision", "fraud_recall")}
    out["field_f1"] = field_scores([(truth[c], got[c]) for c in truth])["f1"]
    out["wrong_amount_not_sent_to_officer"] = sum(c["expected"] != c["got"] and c["decision"] != "query" for c in s["cases"])
    out["misses"] = [{"claim_id": c["claim_id"], "want": [truth[c["claim_id"]][k] for k in ("decision", "payable_amount")], "got": [got[c["claim_id"]]["result"]["decision"], c["got"]]}
                     for c in s["cases"] if not c["ok"]]
    return out


def main():
    out_path = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else ROOT / "evals/reports/cached_blind.json"
    report = {name: replay(name) for name in SETS}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=1))
    for name, r in report.items():
        print(f"{name:14} n={r['claims']} payable exact {r['payable_exact']:.0%} decision {r['decision_accuracy']:.0%} type {r['claim_type_accuracy']:.0%} "
              f"fraud P/R {r['fraud_precision']}/{r['fraud_recall']} F1(fields) {r['field_f1']} unsafe {r['wrong_amount_not_sent_to_officer']} misses {r['misses']}")


if __name__ == "__main__":
    main()
