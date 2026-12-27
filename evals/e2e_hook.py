"""External evaluator: talks only to the public hook, like the client's automated tests. Imports nothing from the app.

    python evals/e2e_hook.py --base https://HOST [--set change|gold|blind_cases..] [--limit N] [--files-base URL]

File links default to the hook's own fixture route (/api/eval/fixtures/...), which serves the synthetic pack while the hook is on.
Sending a claim number again replaces that claim's undecided copy in the app, as a resubmission would.
"""
import argparse
import json
import re
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
RESULT_KEYS = {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
FIELD_KEYS = {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}
DECISIONS, TYPES = {"approve", "partial", "reject", "query"}, {"inpatient", "daycare"}
FLAGS = {"duplicate_bill", "impossible_dates", "total_mismatch", "name_age_mismatch"}


def load(name: str):
    if name == "gold":
        gold = {g["claim_id"]: {**g, "claim_type": "inpatient", "fraud_flags": []} for g in json.loads((ROOT / "data/gold_set_20.json").read_text())}
        gold["CLM008"]["fraud_flags"], gold["CLM016"]["fraud_flags"] = ["total_mismatch"], ["impossible_dates"]  # from the client's own reasons
        index = [c for c in json.loads((ROOT / "data/claims_index.json").read_text()) if c["claim_id"] in gold]
        return "claims", index, gold
    if name == "change":
        policies = json.loads((ROOT / "evals/cache/policies.json").read_text())
        want = {s["claim_id"]: {**s["expected"], "patient_name": policies[s["policy_number"]]["member_name"], "admission_date": s["admission"], "discharge_date": s["discharge"],
                                "diagnosis": re.sub(r"\s*\([A-Z]\d.*\)", "", s["diagnosis"]), "total_billed": sum(a for _, a in s["lines"])}
                for s in json.loads((ROOT / "evals/case_specs.json").read_text())}
        return "change_request_cases", json.loads((ROOT / "data/change_request_cases/index.json").read_text()), want
    return name, json.loads((ROOT / f"data/{name}/index.json").read_text()), json.loads((ROOT / f"data/{name}/expected.json").read_text())


def schema_errors(body: dict) -> list[str]:
    errs = []
    if set(body) != {"status", "result"}:
        errs.append(f"top-level keys {sorted(body)}")
    r = body.get("result") or {}
    if set(r) != RESULT_KEYS:
        errs.append(f"result keys {sorted(r)}")
    if r.get("decision") not in DECISIONS:
        errs.append(f"decision {r.get('decision')}")
    if r.get("claim_type") not in TYPES:
        errs.append(f"claim_type {r.get('claim_type')}")
    if not isinstance(r.get("payable_amount"), (int, float)) or isinstance(r.get("payable_amount"), bool):
        errs.append("payable_amount is not a number")
    if set(r.get("fields") or {}) != FIELD_KEYS:
        errs.append(f"field keys {sorted(r.get('fields') or {})}")
    if not set(r.get("fraud_flags") or []) <= FLAGS:
        errs.append(f"unknown flags {r.get('fraud_flags')}")
    return errs


def same(a, b) -> bool:
    n = lambda v: re.sub(r"[^a-z0-9.]", "", str(int(v) if isinstance(v, float) and v == int(v) else v).lower())
    return n(a) == n(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--set", default="change")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--files-base", default="")
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()
    folder, index, want = load(a.set)
    index = index[: a.limit] if a.limit else index
    base, files_base = a.base.rstrip("/"), (a.files_base or f"{a.base.rstrip('/')}/api/eval/fixtures/{folder}").rstrip("/")
    http, runs = httpx.Client(timeout=60), []
    for c in index:
        body = {"claim_id": c["claim_id"], "policy_number": c["policy_number"], "files": [f"{files_base}/{c['claim_id']}/{f}" for f in c["files"]]}
        if "network" in c:
            body["network"] = c["network"]
        t0 = time.time()
        try:
            r = http.post(f"{base}/api/eval/claims", json=body)
            r.raise_for_status()
            url = r.json()["status_url"]
            runs.append({"claim_id": c["claim_id"], "url": url, "t0": t0, "ack_s": round(time.time() - t0, 2), "states": [], "error": None if url.startswith("https://") or "localhost" not in url else "status_url is local"})
        except Exception as exc:
            runs.append({"claim_id": c["claim_id"], "url": None, "t0": t0, "error": f"submit failed: {exc}", "states": []})
    deadline = time.time() + a.timeout
    while time.time() < deadline and any(x["url"] and "final" not in x for x in runs):
        for x in runs:
            if not x["url"] or "final" in x:
                continue
            try:
                body = http.get(x["url"]).json()
            except Exception as exc:
                x["states"].append(f"poll error {type(exc).__name__}")
                continue
            if not x["states"] or x["states"][-1] != body["status"]:
                x["states"].append(body["status"])
                if body["status"] == "processing" and "started" not in x:
                    x["started"] = time.time()
            if body["status"] in ("ready", "failed"):
                x["final"], x["done"] = body, time.time()
        time.sleep(3)
    cases, lat = [], []
    for x in runs:
        w, final = want[x["claim_id"]], x.get("final")
        row = {"claim_id": x["claim_id"], "states": x["states"], "error": x["error"]}
        if not final:
            row["error"] = row["error"] or "did not finish in time"
        elif final["status"] == "failed":
            row["error"] = "processing failed"
        else:
            r = final["result"]
            row |= {"schema_errors": schema_errors(final), "got": {k: r[k] for k in ("decision", "payable_amount", "claim_type", "fraud_flags")},
                    "want": {k: w[k] for k in ("decision", "payable_amount", "claim_type", "fraud_flags")},
                    "fields_right": {k: same(r["fields"][k], w[k]) for k in FIELD_KEYS}, "total_s": round(x["done"] - x["t0"], 1),
                    "queue_s": round(x.get("started", x["done"]) - x["t0"], 1)}
            row["payable_error"] = abs(r["payable_amount"] - w["payable_amount"])
            row["ok"] = r["payable_amount"] == w["payable_amount"] and r["decision"] == w["decision"] and r["claim_type"] == w["claim_type"] and sorted(r["fraud_flags"]) == sorted(w["fraud_flags"])
            lat.append(row["total_s"])
        cases.append(row)
    done = [c for c in cases if "got" in c]
    n = len(cases)
    errs = [c["payable_error"] for c in done] + [None] * (n - len(done))
    tp = sum(len(set(c["got"]["fraud_flags"]) & set(c["want"]["fraud_flags"])) for c in done)
    said, planted = sum(len(c["got"]["fraud_flags"]) for c in done), sum(len(want[c["claim_id"]]["fraud_flags"]) for c in cases)
    field_hits = [v for c in done for v in c["fields_right"].values()]
    report = {"mode": "D: public hook end to end", "base": base, "set": a.set, "ran": datetime.now(timezone.utc).isoformat(),
              "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
              + ("+uncommitted" if subprocess.run(["git", "status", "--porcelain", "backend", "evals"], capture_output=True, text=True, cwd=ROOT).stdout.strip() else ""),
              "claims": n, "finished": len(done), "failed_or_timed_out": n - len(done), "fully_right": sum(c.get("ok", False) for c in cases),
              "payable_exact": sum(e == 0 for e in errs if e is not None) / n, "payable_mean_error_inr": statistics.mean([e for e in errs if e is not None]) if done else None,
              "payable_max_error_inr": max([e for e in errs if e is not None], default=None),
              "decision_accuracy": sum(c["got"]["decision"] == c["want"]["decision"] for c in done) / n, "claim_type_accuracy": sum(c["got"]["claim_type"] == c["want"]["claim_type"] for c in done) / n,
              "field_accuracy": round(sum(field_hits) / (5 * n), 4), "fraud_precision": round(tp / said, 3) if said else 1.0, "fraud_recall": round(tp / planted, 3) if planted else 1.0,
              "schema_violations": sum(bool(c.get("schema_errors")) for c in done), "query_rate": sum(c["got"]["decision"] == "query" for c in done) / n,
              "wrong_payment_recommendations": sum(c["got"]["decision"] in ("approve", "partial") and not c["ok"] for c in done),
              "latency_s": {"p50": statistics.median(lat), "p95": sorted(lat)[max(0, int(len(lat) * 0.95) - 1)], "max": max(lat)} if lat else None, "cases": cases}
    out = ROOT / f"evals/reports/e2e_hook_{a.set}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=1))
    for c in cases:
        if not c.get("ok"):
            print("MISS", json.dumps(c))


if __name__ == "__main__":
    main()
