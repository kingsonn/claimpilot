"""Regression gates against the frozen baseline manifest. Fails on any unexplained change to a client pack result.

    python evals/gates.py                      # compare with evals/baseline/d4d5d2e/pack_manifest.json
    python evals/gates.py --write-manifest F   # only used once, on the baseline checkout
"""
import json
import sys

from offline import ROOT, run

BASELINE = ROOT / "evals/baseline/d4d5d2e/pack_manifest.json"
EXPLAINED: dict[str, str] = {}  # claim_id -> why its result was allowed to change. Empty: nothing changed.


def results() -> dict:
    policies = json.loads((ROOT / "evals/cache/policies.json").read_text())
    pack = json.loads((ROOT / "data/claims_index.json").read_text())
    change = json.loads((ROOT / "data/change_request_cases/index.json").read_text())
    out = {}
    for name, index, cache, network in (("pack", pack, "pack", None), ("change", change, "change", {c["claim_id"]: c["network"] for c in change})):
        for cid, r in run(index, ROOT / f"evals/cache/{cache}", policies, network).items():
            res = r["result"]
            out[f"{name}:{cid}"] = {"decision": res["decision"], "payable_amount": res["payable_amount"], "claim_type": res["claim_type"],
                                    "rules_version": res["rules_version"], "flags": sorted(r["flags"]), "m7_clauses": sorted(c for c in res["clauses"] if c.startswith("CR-"))}
    return out


def main():
    now = results()
    if "--write-manifest" in sys.argv:
        path = sys.argv[sys.argv.index("--write-manifest") + 1]
        open(path, "w").write(json.dumps(now, indent=1, sort_keys=True))
        print("wrote", len(now))
        return
    base = json.loads(BASELINE.read_text())
    changed = {k: (base.get(k), v) for k, v in now.items() if base.get(k) != v and k.split(":")[1] not in EXPLAINED}
    old_with_m7 = [k for k, v in now.items() if v["rules_version"] == "2026.1" and v["m7_clauses"]]
    print(f"{len(now)} results compared with the baseline: {len(changed)} unexplained changes, {len(old_with_m7)} pre-2027 claims with 2027 rules")
    for k, (a, b) in changed.items():
        print("CHANGED", k, a, "->", b)
    if changed or old_with_m7:
        sys.exit(1)


if __name__ == "__main__":
    main()
