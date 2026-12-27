"""External evaluator: talks only to the public hook, like the client's automated tests. Imports nothing from the app.

    python evals/e2e_hook.py --base https://HOST [--set change|gold|blind_cases..] [--limit N] [--sequential] [--strict] [--allow-local]

--sequential  submit one claim, wait for it to finish, then the next (latency without queueing). Default: submit all, then poll.
--strict      exit 1 unless every claim finished with the exact schema and every expected value right.
--allow-local accept http://localhost status URLs, for a local run only.
File links default to the hook's own fixture route (/api/eval/fixtures/...), which serves the synthetic pack while the hook is on.
Sending a claim number again replaces that claim's undecided copy in the app, as a resubmission would.
"""
import argparse
import ipaddress
import json
import math
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
RESULT_KEYS = {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
FIELD_KEYS = {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}
DECISIONS, TYPES = {"approve", "partial", "reject", "query"}, {"inpatient", "daycare"}
FLAGS = {"duplicate_bill", "impossible_dates", "total_mismatch", "name_age_mismatch"}
STATES = {"queued", "processing", "ready", "failed"}


def load(name: str):
    if name == "gold":
        gold = {g["claim_id"]: {**g, "claim_type": "inpatient", "fraud_flags": []} for g in json.loads((ROOT / "data/gold_set_20.json").read_text(encoding="utf-8"))}
        gold["CLM008"]["fraud_flags"], gold["CLM016"]["fraud_flags"] = ["total_mismatch"], ["impossible_dates"]  # from the client's own reasons
        index = [c for c in json.loads((ROOT / "data/claims_index.json").read_text(encoding="utf-8")) if c["claim_id"] in gold]
        return "claims", index, gold
    if name == "change":
        policies = json.loads((ROOT / "evals/cache/policies.json").read_text(encoding="utf-8"))
        want = {s["claim_id"]: {**s["expected"], "patient_name": policies[s["policy_number"]]["member_name"], "admission_date": s["admission"], "discharge_date": s["discharge"],
                                "diagnosis": re.sub(r"\s*\([A-Z]\d.*\)", "", s["diagnosis"]), "total_billed": sum(a for _, a in s["lines"])}
                for s in json.loads((ROOT / "evals/case_specs.json").read_text(encoding="utf-8"))}
        return "change_request_cases", json.loads((ROOT / "data/change_request_cases/index.json").read_text(encoding="utf-8")), want
    if name == "latency":
        index = json.loads((ROOT / "data/latency_cases/index.json").read_text(encoding="utf-8"))
        return "latency_cases", index, {c["claim_id"]: None for c in index}
    return name, json.loads((ROOT / f"data/{name}/index.json").read_text(encoding="utf-8")), json.loads((ROOT / f"data/{name}/expected.json").read_text(encoding="utf-8"))


def _local(host: str) -> bool:
    if host in ("localhost",) or host.endswith(".localhost") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified
    except ValueError:
        return False


def status_url_error(url, base: str, allow_local: bool = False) -> str | None:
    """The status URL must be absolute, on the host the evaluator called, https when the base is https, and never local unless allowed."""
    if not isinstance(url, str):
        return "status_url is not a string"
    try:
        u, b = urlparse(url), urlparse(base)
        _ = u.port, b.port
    except ValueError:
        return "malformed status URL"
    if u.scheme not in ("http", "https") or not u.hostname:
        return f"status_url is malformed: {url!r}"
    if _local(u.hostname) and not allow_local:
        return f"status_url points to a local address: {url}"
    if b.scheme == "https" and u.scheme != "https":
        return f"status_url is http behind an https base: {url}"
    if u.username is not None or u.password is not None or u.query or u.fragment:
        return "unexpected URL credentials, query or fragment"
    def port(parsed):
        return parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    if u.scheme != b.scheme or port(u) != port(b):
        return "status URL changed origin"
    if u.hostname != b.hostname:
        return f"status_url host {u.hostname} is not the base host {b.hostname}"
    if not re.fullmatch(r"/api/eval/claims/[A-Za-z0-9_-]+", u.path or ""):
        return f"status_url path is unexpected: {u.path}"
    return None


def schema_errors(body: dict) -> list[str]:
    if not isinstance(body, dict):
        return ["expected a JSON object"]
    errs = [] if body.get("status") == "ready" else ["expected ready"]
    if set(body) != {"status", "result"}:
        errs.append(f"top-level keys {sorted(body)}")
    r = body.get("result") if isinstance(body.get("result"), dict) else {}
    if set(r) != RESULT_KEYS:
        errs.append(f"result keys {sorted(r)}")
    if not isinstance(r.get("decision"), str) or r["decision"] not in DECISIONS:
        errs.append(f"decision {r.get('decision')}")
    if not isinstance(r.get("claim_type"), str) or r["claim_type"] not in TYPES:
        errs.append(f"claim_type {r.get('claim_type')}")
    if not isinstance(r.get("payable_amount"), (int, float)) or isinstance(r.get("payable_amount"), bool):
        errs.append("payable_amount is not a number")
    elif r["payable_amount"] < 0 or (isinstance(r["payable_amount"], float) and not math.isfinite(r["payable_amount"])):
        errs.append("invalid payable amount")
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    if any(isinstance(value, (bool, list, dict)) for value in fields.values()):
        errs.append("invalid field value")
    if set(fields) != FIELD_KEYS:
        errs.append(f"field keys {sorted(fields)}")
    if not isinstance(r.get("fraud_flags"), list) or not all(isinstance(flag, str) and flag in FLAGS for flag in r["fraud_flags"]):
        errs.append(f"fraud_flags {r.get('fraud_flags')}")
    return errs


if __package__:
    from .comparison import same
else:
    from comparison import same


def judge(final: dict, want: dict) -> dict:
    """Every component scored on its own; fully right only when the schema and every expected value are right."""
    errs = schema_errors(final)
    if not isinstance(final, dict):
        final = {}
    r = final.get("result") if isinstance(final.get("result"), dict) else {}
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    flags = r.get("fraud_flags")
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        r = {**r, "fraud_flags": None}
    parts = {"schema": not errs, "payable": r.get("payable_amount") == want["payable_amount"], "decision": r.get("decision") == want["decision"],
             "claim_type": r.get("claim_type") == want["claim_type"],
             "fraud_flags": isinstance(r.get("fraud_flags"), list) and sorted(r["fraud_flags"]) == sorted(want["fraud_flags"])}
    fields_right = {k: k in fields and same(fields[k], want[k]) for k in FIELD_KEYS if k in want}
    parts["fields"] = all(fields_right.values())
    payable = r.get("payable_amount")
    return {"schema_errors": errs, "parts": parts, "fields_right": fields_right, "ok": all(parts.values()),
            "predicted_fields": sum(k in fields for k in FIELD_KEYS if k in want),
            "payable_error": abs(payable - want["payable_amount"]) if isinstance(payable, (int, float)) and not isinstance(payable, bool) else None,
            "got": {k: r.get(k) for k in ("decision", "payable_amount", "claim_type", "fraud_flags")}, "want": {k: want[k] for k in ("decision", "payable_amount", "claim_type", "fraud_flags")}}


def summarise(cases: list[dict], meta: dict) -> dict:
    n = len(cases)
    finished = [c for c in cases if "parts" in c or c.get("status") == "ready"]
    done = [c for c in finished if "parts" in c]
    expected = [c for c in cases if c.get("scored", True)]
    count = len(expected)
    rate = lambda part: sum(c["parts"][part] for c in done) / count if count else None
    valid = sum(c.get("schema_errors") == [] for c in finished)
    timed_out = sum(c.get("error") == "did not finish in time" for c in cases)
    fields = sum(len(c.get("expected_fields", FIELD_KEYS)) for c in expected)
    errs = [c["payable_error"] for c in done if c["payable_error"] is not None]
    lat = [c["total_s"] for c in finished if c.get("total_s") is not None]
    tp = sum(len(set(c["got"]["fraud_flags"] or []) & set(c["want"]["fraud_flags"])) for c in done)
    said = sum(len(c["got"]["fraud_flags"] or []) for c in done)
    planted = sum(len(c.get("want_flags", [])) for c in expected)
    non_approvals = [c for c in done if c["want"]["decision"] != "approve"]
    false_approvals = sum(c["got"]["decision"] == "approve" for c in non_approvals)
    predictions = sum(c.get("predicted_fields", len(c["fields_right"])) for c in done)
    correct = sum(sum(c["fields_right"].values()) for c in done)
    costs = [(c.get("timing") or {}).get("estimated_cost_inr") for c in finished]
    costs = [v for v in costs if type(v) in (int, float)]
    pct = lambda xs, q: sorted(xs)[min(len(xs) - 1, max(0, round(q * len(xs)) - 1))] if xs else None
    return {**meta, "claims": n, "submitted": n, "queued": sum("queued" in c.get("states", []) for c in cases),
            "finished": len(finished), "not_finished_or_failed": n - len(finished),
            "failed": n - len(finished) - timed_out, "timed_out": timed_out,
            "scored": len(done), "timing_only": n - count, "schema_valid": valid,
            "fully_right": sum(c["ok"] for c in done),
            "schema_ok": valid / n if n else None, "payable_exact": rate("payable"), "decision_accuracy": rate("decision"), "claim_type_accuracy": rate("claim_type"),
            "fraud_flags_exact": rate("fraud_flags"), "fields_all_right": rate("fields"),
            "false_approvals": false_approvals, "expected_non_approvals_scored": len(non_approvals),
            "false_approval_rate": false_approvals / len(non_approvals) if non_approvals else None,
            "field_micro_f1": round(2 * correct / (fields + predictions), 4) if fields else None,
            "claims_with_cost": len(costs), "estimated_inr_per_measured_claim": round(statistics.mean(costs), 4) if costs else None,
            "field_accuracy": round(sum(v for c in done for v in c["fields_right"].values()) / fields, 4) if fields else None,
            "payable_mean_error_inr": statistics.mean(errs) if errs else None, "payable_max_error_inr": max(errs, default=None),
            "fraud_precision": round(tp / said, 3) if said else None, "fraud_recall": round(tp / planted, 3) if planted else None,
            "query_rate": sum(c["got"]["decision"] == "query" for c in done) / len(done) if done else None,
            "wrong_payment_recommendations": sum(c["got"]["decision"] in ("approve", "partial") and not c["ok"] for c in done),
            "latency_s": {"p50": statistics.median(lat), "p95": pct(lat, 0.95), "max": max(lat)} if lat else None,
            "problems": n - sum(bool(c.get("ok")) and c.get("schema_errors") == [] for c in finished)}


def run_one(http, base, files_base, c, a, deadline) -> dict:
    body = {"claim_id": c["claim_id"], "policy_number": c["policy_number"], "files": [f"{files_base}/{c['claim_id']}/{f}" for f in c["files"]]}
    if "network" in c:
        body["network"] = c["network"]
    x = {"claim_id": c["claim_id"], "t0": time.time(), "states": [], "error": None}
    try:
        r = http.post(f"{base}/api/eval/claims", json=body)
        x["ack_s"] = round(time.time() - x["t0"], 2)
        r.raise_for_status()
        reply = r.json()
        if set(reply) != {"status_url"}:
            x["error"] = f"POST reply keys {sorted(reply)}"
        x["url"] = reply.get("status_url")
        x["error"] = x["error"] or status_url_error(x["url"], base, a.allow_local)
    except Exception as exc:
        x["error"] = f"submit failed: {type(exc).__name__}: {exc}"
    if x["error"]:
        x["url"] = None
    return x


def poll(http, x, deadline):
    while time.time() < deadline and x.get("url") and "final" not in x:
        poll_once(http, x)
        if "final" not in x:
            time.sleep(3)


def poll_once(http, x):
    try:
        body = http.get(x["url"]).raise_for_status().json()
    except Exception as exc:
        x["states"].append(f"poll error {type(exc).__name__}")
        return
    status = body.get("status") if isinstance(body, dict) else None
    if not isinstance(status, str) or status not in STATES:
        x["error"], x["final"], x["done"] = f"unknown status {status!r}", None, time.time()
        return
    if not x["states"] or x["states"][-1] != status:
        x["states"].append(status)
    if status in ("ready", "failed"):
        x["final"], x["done"] = body, time.time()
        try:
            x["stable"] = http.get(x["url"]).raise_for_status().json() == body
        except (httpx.HTTPError, ValueError):
            x["stable"] = False


def read_timing(http, url):
    """Timing is optional. Do not let diagnostics destroy a scored batch."""
    try:
        data = http.get(f"{url}/timing").raise_for_status().json()
    except (ValueError, httpx.HTTPError):
        return None
    if not isinstance(data, dict):
        return None
    def valid(v):
        return type(v) in (int, float) and 0 <= v < math.inf
    stages = data.get("stage_ms")
    if not isinstance(stages, dict) or not all(valid(v) for v in stages.values()):
        data.pop("stage_ms", None)
    for key in ("queue_wait_s", "estimated_cost_inr"):
        if not valid(data.get(key)):
            data.pop(key, None)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--set", default="change")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--files-base", default="")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--sequential", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--allow-local", action="store_true")
    ap.add_argument("--tag", default="")
    a = ap.parse_args(argv)
    folder, index, want = load(a.set)
    index = index[: a.limit] if a.limit else index
    base = a.base.rstrip("/")
    files_base = (a.files_base or f"{base}/api/eval/fixtures/{folder}").rstrip("/")
    http, runs = httpx.Client(timeout=60), []
    if a.sequential:
        for c in index:
            x = run_one(http, base, files_base, c, a, None)
            poll(http, x, time.time() + a.timeout)
            runs.append(x)
    else:
        runs = [run_one(http, base, files_base, c, a, None) for c in index]
        deadline = time.time() + a.timeout
        while time.time() < deadline and any(x.get("url") and "final" not in x for x in runs):
            for x in runs:
                if x.get("url") and "final" not in x:
                    poll_once(http, x)
            time.sleep(3)
    cases = []
    for x in runs:
        w, final = want[x["claim_id"]], x.get("final")
        row = {"scored": w is not None, "expected_fields": sorted(FIELD_KEYS.intersection(w or {})), "claim_id": x["claim_id"], "states": x["states"], "error": x["error"], "ack_s": x.get("ack_s"), "want_flags": w["fraud_flags"] if w else []}
        if w is None and final is not None:
            row |= {"scored": False, "status": final.get("status"), "schema_errors": schema_errors(final) if final.get("status") == "ready" else None,
                    "total_s": round(x["done"] - x["t0"], 1), "ok": final.get("status") == "ready" and not schema_errors(final) and x.get("stable", False)}
            row["error"] = row["error"] or (None if row["ok"] else f"status {final.get('status')}")
            row["timing"] = read_timing(http, x["url"])
        elif final is None:
            row["error"] = row["error"] or "did not finish in time"
        elif final.get("status") == "failed":
            row["error"] = "processing failed"
        else:
            row |= judge(final, w)
            row["total_s"] = round(x["done"] - x["t0"], 1)
            if not x.get("stable", True):
                row["ok"], row["error"] = False, "status changed on a second poll after ready"
            row["timing"] = read_timing(http, x["url"])
        cases.append(row)
    sha = lambda: subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "evals", ":!evals/reports"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    try:
        deployed = http.get(f"{base}/api/version").json()
    except Exception:
        deployed = None
    mode = "sequential" if a.sequential else "concurrent"
    report = summarise(cases, {"mode": f"D: public hook end to end, {mode}", "base": base, "set": a.set, "ran": datetime.now(timezone.utc).isoformat(),
                               "evaluator_commit": sha() + ("+uncommitted" if dirty else ""), "app_version": deployed, "strict": a.strict})
    stages = [c["timing"]["stage_ms"] for c in cases if c.get("timing") and c["timing"].get("stage_ms")]
    if stages:
        report["stage_ms_median"] = {k: statistics.median(s[k] for s in stages if k in s) for k in sorted({k for s in stages for k in s})}
        waits = [c["timing"]["queue_wait_s"] for c in cases if c.get("timing") and c["timing"].get("queue_wait_s") is not None]
        report["queue_wait_s_median"] = statistics.median(waits) if waits else None
        report["ack_s_median"] = statistics.median([c["ack_s"] for c in cases if c.get("ack_s") is not None] or [0])
    report["cases"] = cases
    out = ROOT / f"evals/reports/e2e_hook_{a.set}_{mode}{('_' + a.tag) if a.tag else ''}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=1))
    for c in cases:
        if not c.get("ok"):
            print("MISS", json.dumps({k: c.get(k) for k in ("claim_id", "error", "schema_errors", "parts", "got", "want", "fields_right")}))
    return 1 if a.strict and report["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
