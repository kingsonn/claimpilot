"""Iteration 6: /api/version, readiness, hook timing route, status contract, latency fixture, traversal. No Azure calls (uses latest existing hook claim).
Run: cd /app/backend && python -m pytest tests/test_iter6_targeted.py -n 0 -v
"""
import os

import pytest
import requests
from pymongo import MongoClient

from tests.backend_test import BASE_URL


def _env(name):
    if os.environ.get(name):
        return os.environ[name]
    for line in open("/app/backend/.env"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"')


@pytest.fixture(scope="module")
def hook_claim_id():
    db = MongoClient(_env("MONGO_URL"))[_env("DB_NAME")]
    c = db.claims.find_one({"source": "hook", "status": {"$in": ["ready", "decided"]}}, sort=[("received_at", -1)])
    if not c:
        pytest.skip("no finished hook claim in DB")
    return c["_id"]


# --- /api/version (no auth)
def test_version():
    r = requests.get(f"{BASE_URL}/api/version", timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"commit", "uncommitted_backend_changes", "source", "rules_versions"}
    assert isinstance(d["commit"], str) and len(d["commit"]) >= 7
    assert isinstance(d["uncommitted_backend_changes"], bool)
    assert d["rules_versions"] == sorted(d["rules_versions"]) and "2026.1" in d["rules_versions"]


# --- readiness
@pytest.mark.parametrize("q", ["", "?require_workers=true"])
def test_ready(q):
    r = requests.get(f"{BASE_URL}/api/health/ready{q}", timeout=30)
    assert r.status_code == 200
    assert r.json()["can_process_new_claims"] is True


# --- timing route
def test_timing_unknown_404():
    assert requests.get(f"{BASE_URL}/api/eval/claims/does-not-exist/timing", timeout=30).status_code == 404


def test_timing_known(hook_claim_id):
    r = requests.get(f"{BASE_URL}/api/eval/claims/{hook_claim_id}/timing", timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("stage_ms", "queue_wait_s", "received_to_ready_s", "pages"):
        assert k in d
    assert isinstance(d["stage_ms"], dict) and "total" in d["stage_ms"]
    assert d["received_to_ready_s"] > 0 and d["queue_wait_s"] >= 0
    assert d["pages"] >= 1


# --- status contract unchanged
def test_status_contract_keys(hook_claim_id):
    d = requests.get(f"{BASE_URL}/api/eval/claims/{hook_claim_id}", timeout=30).json()
    assert set(d) == {"status", "result"} and d["status"] == "ready"
    assert set(d["result"]) == {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
    assert set(d["result"]["fields"]) == {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}


# --- fixtures
def test_latency_fixture():
    r = requests.get(f"{BASE_URL}/api/eval/fixtures/latency_cases/L10/claim.pdf", timeout=60)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


@pytest.mark.parametrize("p", ["latency_cases/..%2F..%2Fbackend/.env", "latency_cases/L10/..%2F..%2F..%2Fbackend%2F.env",
                               "nope/L10/claim.pdf", "latency_cases/L10/missing.pdf", "latency_cases/..%2Findex.json/x"])
def test_fixture_traversal_404(p):
    assert requests.get(f"{BASE_URL}/api/eval/fixtures/{p}", timeout=30).status_code == 404
