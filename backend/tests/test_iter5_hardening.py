"""Iteration 5: production hardening — hook contract, fixture safety, auth on officer APIs, readiness probe.
Makes ONE real hook submission (CR-03, costs Azure). Run: cd /app/backend && python -m pytest tests/test_iter5_hardening.py -n 0 -v
"""
import time
from urllib.parse import urlparse

import pytest
import requests

from tests.backend_test import BASE_URL

FIX = f"{BASE_URL}/api/eval/fixtures/change_request_cases/CR-03"


# --- readiness probe (no auth, no claim data)
def test_health_ready():
    r = requests.get(f"{BASE_URL}/api/health/ready", timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["database"] == "ok"
    assert d["workers_alive"] >= 1
    assert set(d["queue"]) >= {"queued", "processing", "failed_last_day", "oldest_queued_seconds"}
    assert set(d["core_outbox"]) == {"pending", "sent", "needs_check", "mismatch", "failed"}
    assert isinstance(d["ai_paused"], bool)
    assert set(d["core"]) == {"calls", "retries", "session_renewals", "last_error"}
    txt = r.text.lower()
    for leak in ("patient", "claim_id", "policy_number", "diagnosis", "stH24".lower()):
        assert leak not in txt


# --- officer APIs stay protected while the hook is on
@pytest.mark.parametrize("path", ["/api/claims", "/api/audit", "/api/settings/approval"])
def test_officer_routes_need_token(path):
    assert requests.get(f"{BASE_URL}{path}", timeout=30).status_code == 401


# --- fixture route safety
def test_fixture_ok():
    r = requests.get(f"{BASE_URL}/api/eval/fixtures/claims/CLM001/scan_01.pdf", timeout=30)
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"


@pytest.mark.parametrize("path", [
    "/api/eval/fixtures/claims/..%2F..%2Fbackend/.env",
    "/api/eval/fixtures/claims/..%2F..%2F..%2Fbackend%2F.env",
    "/api/eval/fixtures/policies/x/smart_policy_wording.pdf",
    "/api/eval/fixtures/claims/CLM001/..%2F..%2F..%2Fbackend%2Fserver.py",
    "/api/eval/fixtures/claims/CLM001/nope.pdf",
])
def test_fixture_blocked(path):
    r = requests.get(f"{BASE_URL}{path}", timeout=30)
    assert r.status_code == 404, (path, r.status_code)
    assert b"MONGO_URL" not in r.content and b"CLERK" not in r.content


def test_hook_unknown_run_404():
    assert requests.get(f"{BASE_URL}/api/eval/claims/does-not-exist", timeout=30).status_code == 404


def test_hook_bad_body_422():
    assert requests.post(f"{BASE_URL}/api/eval/claims", json={"claim_id": "x"}, timeout=30).status_code == 422


# --- hook contract end to end (one real claim)
def test_hook_cr03_contract():
    body = {"claim_id": "CR-03", "policy_number": "STH2400111",
            "files": [f"{FIX}/scan_01.pdf", f"{FIX}/IMG_2201.jpg", f"{FIX}/IMG_2202.jpg"], "network": False}
    r = requests.post(f"{BASE_URL}/api/eval/claims", json=body, timeout=60)
    assert r.status_code == 200, r.text
    assert list(r.json()) == ["status_url"]
    url = r.json()["status_url"]
    u = urlparse(url)
    assert u.scheme == "https" and u.netloc == urlparse(BASE_URL).netloc, url
    seen, d = [], None
    for _ in range(60):
        d = requests.get(url, timeout=30).json()
        seen.append(d["status"])
        if d["status"] in ("ready", "failed"):
            break
        assert list(d) == ["status"], d
        time.sleep(5)
    print("statuses:", sorted(set(seen)))
    assert d["status"] == "ready", d
    assert set(d) == {"status", "result"}
    res = d["result"]
    assert set(res) == {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
    assert set(res["fields"]) == {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}
    assert res["decision"] == "partial"
    assert res["payable_amount"] == 27200
    assert res["claim_type"] == "inpatient"
    assert res["fraud_flags"] == []
    print("result:", res)
    for _ in range(3):
        time.sleep(2)
        assert requests.get(url, timeout=30).json() == d
