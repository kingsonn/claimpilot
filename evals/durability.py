"""Crash test of the queue: 600 claims, two worker processes, one killed without warning halfway. No AI calls.

    python evals/durability.py       # uses its own throw-away database, removed at the end
"""
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

from offline import ROOT, load_pages, run

CLAIMS = 600


def main():
    from dotenv import dotenv_values
    from pymongo import MongoClient
    name = f"starr_crash_test_{uuid.uuid4().hex[:6]}"
    settings = {**dotenv_values(ROOT / "backend/.env"), **os.environ, "DB_NAME": name, "AZURE_API_KEY": "", "WORKER_CONCURRENCY": "3"}
    mongo = MongoClient(settings["MONGO_URL"])
    db, workers = mongo[name], []
    policies = json.loads((ROOT / "evals/cache/policies.json").read_text())
    index = [c for c in json.loads((ROOT / "data/claims_index.json").read_text()) if c["claim_id"] not in ("CLM008", "CLM041")]
    want = run(index, ROOT / "evals/cache/pack", policies)
    try:
        t = datetime.now(timezone.utc)
        db.policies.insert_many([{"_id": k, "policy": v, "fetched_at": t} for k, v in policies.items()])
        for i in range(CLAIMS):
            c, key = index[i % len(index)], f"c{i:04}"
            tag = "".join(chr(97 + int(d)) for d in str(i))
            rows = load_pages(ROOT / "evals/cache/pack", c["claim_id"])
            for p in rows:
                p["data"].update(hospital=p["data"]["hospital"] and f"{p['data']['hospital']} {tag}", bill_number=p["data"]["bill_number"] and f"{p['data']['bill_number']}{tag}")
            db.pages.insert_many([{"_id": f"{key}-{n}", "claim": key, "index": n, "blob": None, **{k: p[k] for k in ("file", "data", "usage", "words")}} for n, p in enumerate(rows)])
            db.claims.insert_one({"_id": key, "claim_id": key, "sample": c["claim_id"], "policy_number": c["policy_number"], "source": "test", "files": [], "network": None, "status": "queued", "stage": "Waiting", "rendered": True,
                                  "progress": {"done": 0, "total": len(rows)}, "received_at": t, "job": {"run_after": t, "attempts": 0}, "corrections": {}, "version": 0, "superseded": False})
        started = time.monotonic()
        workers = [subprocess.Popen([sys.executable, "-m", "copilot.worker"], cwd=ROOT / "backend", env=settings, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(2)]
        killed = cut_off = None
        while (done := db.claims.count_documents({"status": {"$in": ["ready", "failed"]}})) < CLAIMS and time.monotonic() - started < 270:
            if killed is None and done > CLAIMS / 2:
                workers[0].kill()
                workers[0].wait()
                killed, cut_off = done, db.claims.count_documents({"status": "processing"})
            time.sleep(0.2)
        rows = list(db.claims.find({}, {"sample": 1, "status": 1, "result.payable_amount": 1, "job.attempts": 1}))
        out = {"claims": CLAIMS, "ready": sum(r["status"] == "ready" for r in rows), "right_amount": sum(r.get("result", {}).get("payable_amount") == want[r["sample"]]["result"]["payable_amount"] for r in rows),
               "killed_after": killed, "in_progress_at_kill": cut_off, "picked_up_again": sum(r["job"]["attempts"] > 1 for r in rows), "finished_twice": sum(x["n"] > 1 for x in db.audit.aggregate([{"$match": {"action": "adjudicated"}}, {"$group": {"_id": "$claim", "n": {"$sum": 1}}}])),
               "seconds": round(time.monotonic() - started)}
        (ROOT / "evals/durability_results.json").write_text(json.dumps(out, indent=1))
        print(json.dumps(out))
    finally:
        for w in workers:
            w.kill()
        assert name.startswith("starr_crash_test_")
        mongo.drop_database(name)


if __name__ == "__main__":
    main()
