"""Two officers, two claims, one policy, the same moment: together they may not pay more than the sum insured. Needs MongoDB."""
import json
import os
import subprocess
import sys
import uuid

import pytest

SCRIPT = """
import asyncio, json
from copilot import api, store
from copilot.store import db, now
async def main():
    await store.ensure_indexes()
    for i in range(6):
        await db.claims.insert_one({"_id": f"c{i}", "claim_id": f"C{i}", "policy_number": "P1", "status": "ready", "version": 0, "superseded": False, "received_at": now(), "fast_lane": False,
            "policy": {"sum_insured": 100000, "start_date": "2024-01-01"}, "record": {"fields": {"admission_date": {"value": "2026-05-01"}}},
            "result": {"decision": "approve", "payable_amount": 40000, "rules_version": "2026.1", "reasons": [], "queries": []}})
    who = {"email": "o@x", "name": "O", "user_id": "u"}
    claims = await db.claims.find({}).to_list(10)
    done = await asyncio.gather(*[api.save_decision(c, who, "approve", "approve", 40000, "") for c in claims], return_exceptions=True)
    print(json.dumps([sum(isinstance(d, dict) for d in done), await db.outbox.count_documents({}), await db.locks.count_documents({})]))
asyncio.get_event_loop().run_until_complete(main())
"""


def test_parallel_decisions_never_spend_the_sum_insured_twice():
    from dotenv import dotenv_values
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    url = dotenv_values(f"{root}/backend/.env").get("MONGO_URL") or os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    mongo, name = MongoClient(url, serverSelectionTimeoutMS=1500), f"starr_race_test_{uuid.uuid4().hex[:6]}"
    try:
        mongo.admin.command("ping")
    except PyMongoError:
        pytest.skip("MongoDB is not running")
    env = {**os.environ, "MONGO_URL": url, "DB_NAME": name, "PYTHONPATH": f"{root}/backend"}
    try:
        run = subprocess.run([sys.executable, "-c", SCRIPT], env=env, cwd=f"{root}/backend", capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, run.stderr[-800:]
        assert json.loads(run.stdout.splitlines()[-1]) == [2, 2, 0]
    finally:
        mongo.drop_database(name)
