"""
Iteration-4: Handwriting check, Approval share setting, Morning briefing (+ simulator regression).
Reuses Clerk helpers from backend_test.py. Restores approval share to 95 at the end.
"""
import time

import pytest
import requests

from tests.backend_test import BASE_URL, ensure_user, token_for

FIXTURE = "/app/test_reports/fixtures/generated_handwriting_rx.jpg"


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(scope="module")
def admin():
    return token_for(ensure_user("admin")[0]["id"])


@pytest.fixture(scope="module")
def officer():
    return token_for(ensure_user("officer")[0]["id"])


def all_claims(tok, view="all"):
    out, skip = [], 0
    while True:
        r = requests.get(f"{BASE_URL}/api/claims", headers=H(tok), params={"view": view, "skip": skip, "limit": 200})
        assert r.status_code == 200
        d = r.json()
        out += d["claims"]
        skip += 200
        if skip >= d["total"]:
            return out


# ---------- Morning briefing ----------
class TestBriefing:
    def test_no_token_401(self):
        assert requests.get(f"{BASE_URL}/api/briefing").status_code == 401

    def test_officer_briefing_shape(self, officer):
        r = requests.get(f"{BASE_URL}/api/briefing", headers=H(officer))
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ("name", "open", "decided_last_day", "waiting_for_papers", "urgent", "quick", "due_soon", "mine", "rule"):
            assert k in d
        for g in ("urgent", "quick", "due_soon"):
            assert isinstance(d[g]["count"], int)
            assert len(d[g]["claims"]) <= 5
            assert len(d[g]["claims"]) <= d[g]["count"]
        # quick sign-offs must equal fast lane count
        fast = requests.get(f"{BASE_URL}/api/claims", headers=H(officer), params={"view": "fast", "limit": 1}).json()["total"]
        assert d["quick"]["count"] == fast
        # urgent is sorted most-late first
        hl = [c["hours_left"] for c in d["urgent"]["claims"]]
        assert hl == sorted(hl)

    def test_waiting_account_denied(self):
        u, _ = ensure_user("waiting_iter3")  # access closed by iteration-3 suite; reused so no new users row is created
        tok = token_for(u["id"])
        me = requests.get(f"{BASE_URL}/api/me", headers=H(tok)).json()
        if me.get("access") == "active":
            pytest.skip("waiting_iter3 account is active")
        assert requests.get(f"{BASE_URL}/api/briefing", headers=H(tok)).status_code == 403


# ---------- Handwriting ----------
class TestHandwritingValidation:
    def test_no_truth_422(self, officer):
        with open(FIXTURE, "rb") as f:
            r = requests.post(f"{BASE_URL}/api/handwriting", headers=H(officer), files={"file": ("x.jpg", f, "image/jpeg")}, data={"note": "TEST_"})
        assert r.status_code == 422
        assert "Type what the paper really says" in r.json()["detail"]

    def test_bad_total_422(self, officer):
        with open(FIXTURE, "rb") as f:
            r = requests.post(f"{BASE_URL}/api/handwriting", headers=H(officer), files={"file": ("x.jpg", f, "image/jpeg")}, data={"printed_total": "abc"})
        assert r.status_code == 422
        assert "number" in r.json()["detail"]

    def test_non_image_415(self, officer):
        r = requests.post(f"{BASE_URL}/api/handwriting", headers=H(officer), files={"file": ("x.txt", b"hello world", "text/plain")}, data={"patient_name": "TEST_x"})
        assert r.status_code == 415

    def test_unauth_401(self):
        assert requests.get(f"{BASE_URL}/api/handwriting").status_code == 401

    def test_unknown_404(self, officer):
        assert requests.get(f"{BASE_URL}/api/handwriting/nope-123", headers=H(officer)).status_code == 404
        assert requests.delete(f"{BASE_URL}/api/handwriting/nope-123", headers=H(officer)).status_code == 404


class TestHandwritingRead:
    def test_upload_read_score_remove(self, officer):
        with open(FIXTURE, "rb") as f:
            r = requests.post(f"{BASE_URL}/api/handwriting", headers=H(officer), files={"file": ("TEST_api_rx.jpg", f, "image/jpeg")},
                              data={"note": "TEST_api", "patient_name": "Sunita Devi", "printed_total": "12,500", "diagnosis": "Dengue fever"})
        assert r.status_code == 202, r.text
        sid = r.json()["id"]
        try:
            row = None
            for _ in range(30):
                time.sleep(3)
                row = requests.get(f"{BASE_URL}/api/handwriting/{sid}", headers=H(officer)).json()
                if row["status"] != "reading":
                    break
            assert row["status"] == "done", row.get("error")
            sc = row["score"]
            assert sc["fields_checked"] == 3
            assert {f["key"] for f in sc["fields"]} == {"patient_name", "printed_total", "diagnosis"}
            assert all(f["result"] in ("right", "wrong", "missed") for f in sc["fields"])
            print("score", [(f["key"], f["result"], f["read"]) for f in sc["fields"]])
            assert sc["text_accuracy"] is None
            img = requests.get(f"{BASE_URL}/api/handwriting/{sid}/image", headers=H(officer))
            assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg" and img.content[:3] == b"\xff\xd8\xff"
            lst = requests.get(f"{BASE_URL}/api/handwriting", headers=H(officer)).json()
            assert any(s["id"] == sid for s in lst["samples"])
            assert lst["summary"]["read"] >= 1
        finally:
            d = requests.delete(f"{BASE_URL}/api/handwriting/{sid}", headers=H(officer))
            assert d.status_code == 200
        assert requests.get(f"{BASE_URL}/api/handwriting/{sid}", headers=H(officer)).status_code == 404
        lst = requests.get(f"{BASE_URL}/api/handwriting", headers=H(officer)).json()
        assert not any(s["id"] == sid for s in lst["samples"])


# ---------- Approval share ----------
class TestApproval:
    def test_get_default(self, officer):
        r = requests.get(f"{BASE_URL}/api/settings/approval", headers=H(officer))
        assert r.status_code == 200
        d = r.json()
        assert d["default"] == 95 and isinstance(d["percent"], int) and isinstance(d["history"], list)

    def test_officer_put_403(self, officer):
        r = requests.put(f"{BASE_URL}/api/settings/approval", headers=H(officer), json={"percent": 100, "reason": "TEST_ officer try"})
        assert r.status_code == 403

    def test_unauth(self):
        assert requests.get(f"{BASE_URL}/api/settings/approval").status_code == 401
        assert requests.put(f"{BASE_URL}/api/settings/approval", json={"percent": 100, "reason": "xxxxxx"}).status_code == 401

    @pytest.mark.parametrize("body", [{"percent": 49, "reason": "TEST_ low"}, {"percent": 101, "reason": "TEST_ high"}, {"percent": 90, "reason": "abc"}])
    def test_invalid_422(self, admin, body):
        assert requests.put(f"{BASE_URL}/api/settings/approval", headers=H(admin), json=body).status_code == 422

    def test_change_to_100_and_restore(self, admin):
        cur = requests.get(f"{BASE_URL}/api/settings/approval", headers=H(admin)).json()["percent"]
        assert cur == 95, f"expected start 95 got {cur}"
        before = {c["id"]: c for c in all_claims(admin)}
        try:
            r = requests.put(f"{BASE_URL}/api/settings/approval", headers=H(admin), json={"percent": 100, "reason": "TEST_ client says approve = full"})
            assert r.status_code == 200, r.text
            d = r.json()
            ready = [c for c in before.values() if c["status"] == "ready"]
            assert d["from"] == 95 and d["percent"] == 100
            print("rechecked", d["rechecked_claims"], "ready", len(ready))
            time.sleep(8)
            after = {c["id"]: c for c in all_claims(admin)}
            g = requests.get(f"{BASE_URL}/api/settings/approval", headers=H(admin)).json()
            assert g["percent"] == 100
            h = g["history"][0]
            assert h["from"] == 95 and h["to"] == 100 and h["by"] == "admin+clerk_test@example.com" and "TEST_" in h["reason"]
            problems, flipped = [], 0
            for cid, b in before.items():
                a = after.get(cid)
                if not a or not b.get("result"):
                    continue
                if b["status"] == "decided":
                    if (a.get("officer") or {}).get("decision") != (b.get("officer") or {}).get("decision"):
                        problems.append(f"decided changed {b['claim_id']}")
                    continue
                if b["status"] != "ready" or a["status"] != "ready":
                    continue
                if a["result"]["payable_amount"] != b["result"]["payable_amount"]:
                    problems.append(f"payable changed {b['claim_id']} {b['result']['payable_amount']}->{a['result']['payable_amount']}")
                billed, paid = b["result"]["billed_from_lines"], b["result"]["payable_amount"]
                if b["result"]["decision"] == "approve" and paid < billed:
                    if a["result"]["decision"] != "partial":
                        problems.append(f"{b['claim_id']} approve->{a['result']['decision']} paid {paid}/{billed}")
                    else:
                        flipped += 1
                if b["result"]["decision"] == "approve" and paid >= billed and a["result"]["decision"] != "approve":
                    problems.append(f"{b['claim_id']} full pay no longer approve")
            print("flipped approve->partial:", flipped)
            assert not problems, problems
        finally:
            r = requests.put(f"{BASE_URL}/api/settings/approval", headers=H(admin), json={"percent": 95, "reason": "restore after test"})
            assert r.status_code == 200
        time.sleep(6)
        assert requests.get(f"{BASE_URL}/api/settings/approval", headers=H(admin)).json()["percent"] == 95
        restored = {c["id"]: c for c in all_claims(admin)}
        diffs = [b["claim_id"] for cid, b in before.items() if b["status"] == "ready" and cid in restored and restored[cid].get("result") and b.get("result")
                 and restored[cid]["result"]["decision"] != b["result"]["decision"]]
        assert not diffs, f"decisions not restored: {diffs}"


# ---------- Simulator regression ----------
class TestSimulator:
    def test_simulate_defaults(self, officer):
        r = requests.post(f"{BASE_URL}/api/simulate", headers=H(officer), json={})
        assert r.status_code in (200, 422), r.text
        if r.status_code == 200:
            d = r.json()
            assert d["claims"] > 0 and "plans" in d
