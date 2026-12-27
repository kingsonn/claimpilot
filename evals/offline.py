"""Runs the real merge, fraud and rules code on cached page readings. Shared by the evals and quick checks."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from copilot import assemble, fraud, rules  # noqa: E402


def load_pages(cache: Path, claim_id: str) -> list[dict]:
    pages = json.loads((cache / f"{claim_id}.json").read_text())
    return [{**p, "id": f"{claim_id}-p{i}", "index": i} for i, p in enumerate(pages)]


def run(index: list[dict], cache: Path, policies: dict, network: dict | None = None, ruleset=None, seen: list | None = None, approve_ratio=rules.APPROVE_RATIO) -> dict:
    """Processes claims in arrival order, like the live queue does."""
    out, seen = {}, seen if seen is not None else []
    for c in index:
        cid, pages, policy = c["claim_id"], load_pages(cache, c["claim_id"]), policies[c["policy_number"]]
        record = assemble.assemble(pages)
        matches = [m for m in seen if m["claim_id"] != cid and any(assemble.same_bill(m, b) for b in record["bills"])]
        blocking, advice = fraud.detect(record, pages, policy, matches)
        facts = assemble.facts(record, (network or {}).get(cid))
        res = rules.adjudicate(facts, policy, ruleset, approve_ratio)
        if blocking:
            res["decision"] = "query"
        seen += [{"claim_id": cid, **assemble.index_row(b)} for b in record["bills"]]
        out[cid] = {"result": res, "flags": [b["flag"] for b in blocking], "signals": blocking, "advice": advice, "fields": record["fields"], "pages": pages}
    return out
