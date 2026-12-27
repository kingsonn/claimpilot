"""Hardening pass, 27 December 2026: approval share, day-care eligibility, M7 boundaries, co-pay table, sum insured order,
financial invariants, corroborated duplicates, core reconciliation and the hook's HTTP contract. Expected rupees are worked by hand."""
import itertools
from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from copilot import assemble, fraud, hook, pipeline, rules
from tests.test_rules import FAMILY, SENIOR, SMART, claim

SMART_60 = {**SMART, "dob": "1966-06-01", "age": 60}
SMART_61 = {**SMART, "dob": "1965-06-01", "age": 61}


def pay(c, p, share="0.95"):
    return rules.adjudicate(c, p, approve_ratio=Decimal(share))


def lines_paying(payable: int, billed: int):
    """Pharmacy pays in full and gloves are never paid, so payable and billed can be set exactly."""
    return (("Pharmacy", payable), ("Gloves", billed - payable)) if billed > payable else (("Pharmacy", payable),)


# Approval share: only the label moves
@pytest.mark.parametrize("payable,billed,share,label", [
    (100000, 100000, "0.95", "approve"), (100000, 100000, "1", "approve"),
    (99990, 100000, "0.95", "approve"), (99990, 100000, "1", "partial"),
    (98000, 100000, "0.95", "approve"), (95000, 100000, "0.95", "approve"),
    (94999, 100000, "0.95", "partial"), (50000, 100000, "0.5", "approve")])
def test_approval_share_boundaries(payable, billed, share, label):
    r = pay(claim(adm="2026-11-10", dis="2026-11-12", lines=lines_paying(payable, billed)), SMART, share)
    assert (r["decision"], r["payable_amount"], r["approve_share_pct"]) == (label, payable, float(Decimal(share) * 100))


def test_zero_payable_is_reject_and_missing_admission_is_query():
    assert pay(claim(adm="2026-11-10", dis="2026-11-12", lines=(("Gloves", 900),)), SMART)["decision"] == "reject"
    assert pay(claim(adm=None, dis="2026-11-12"), SMART)["decision"] == "query"


def test_share_never_changes_rupees_for_discount_copay_and_combined_cuts():
    cases = [(claim(adm="2026-11-10", dis="2026-11-12", discount=2000, lines=(("Pharmacy", 50000),)), SMART),
             (claim(adm="2026-11-10", dis="2026-11-12"), SENIOR), (claim(network=False), SMART_61),
             (claim(lines=(("Single room @ Rs 9000 x 2", 18000), ("Nursing", 4000), ("Pharmacy", 9000), ("Gloves", 300)), network=False), SENIOR)]
    for c, p in cases:
        assert len({pay(c, p, s)["payable_amount"] for s in ("0.5", "0.95", "1")}) == 1
    assert pay(*cases[0])["payable_amount"] == 48000


# Day-care: classification, eligibility, money, decision are separate
@pytest.mark.parametrize("diagnosis,procedure,text,eligible", [
    ("Cataract", "Phacoemulsification with IOL", "", True), ("Chronic kidney disease", "Haemodialysis", "", True),
    ("Carcinoma colon", "Chemotherapy cycle 3", "", True), ("Kidney stones", "ESWL", "", True), ("Chronic tonsillitis", "Adenotonsillectomy", "", True),
    ("Dyspepsia", "Upper GI endoscopy (OGD)", "", True),
    ("Kidney stones", None, "", False), ("Chronic tonsillitis", None, "", False), ("Suspected cataract", None, "", False),
    ("Carcinoma breast", None, "Chemotherapy advised from next week", False), ("Cataract", None, "Patient planned for phaco surgery", False),
    ("Dengue fever", None, "Day care admission", False), ("Fever", None, "", False), ("Routine consultation", None, "", False),
    ("Abdominal pain", "Ultrasound abdomen", "", False)])
def test_day_care_eligibility_after_2027(diagnosis, procedure, text, eligible):
    r = pay(claim(adm="2027-02-02", dis="2027-02-02", diagnosis=diagnosis, procedure=procedure, discharge_text=text), SMART)
    assert r["claim_type"] == "daycare"
    assert (r["decision"] != "query") == eligible
    if not eligible:
        assert any("Annexure II" in q for q in r["queries"]) and r["payable_amount"] > 0


def test_bill_line_is_evidence_of_the_procedure():
    c = claim(adm="2027-02-02", dis="2027-02-02", diagnosis="CKD stage 5", lines=(("Dialysis procedure charges", 4000), ("Consumables", 1000)))
    assert pay(c, SMART)["decision"] == "approve"


def test_same_day_before_2027_stays_inpatient_and_asks_when_no_procedure():
    dengue = pay(claim(adm="2026-12-20", dis="2026-12-20", diagnosis="Dengue fever"), SMART)
    dialysis = pay(claim(adm="2026-12-20", dis="2026-12-20", diagnosis="CKD", procedure="Haemodialysis"), SMART)
    assert (dengue["claim_type"], dengue["decision"]) == ("inpatient", "query")
    assert (dialysis["claim_type"], dialysis["decision"]) == ("inpatient", "approve") and dialysis["notes"]


def test_uncertain_day_care_is_never_rejected_and_exclusions_still_win():
    assert pay(claim(adm="2027-02-02", dis="2027-02-02", diagnosis="Fever"), SMART)["decision"] == "query"
    waiting = pay(claim(adm="2027-02-02", dis="2027-02-02", diagnosis="Kidney stones"), {**SMART, "start_date": "2026-01-01"})
    assert (waiting["decision"], waiting["clauses"]) == ("reject", ["3.2"])


# M7 date boundaries: admission date decides, nothing else
def test_rules_version_follows_admission_only():
    assert pay(claim(adm="2026-12-31", dis="2027-01-02"), SMART)["rules_version"] == "2026.1"
    assert pay(claim(adm="2027-01-01", dis="2027-01-03"), SMART)["rules_version"] == "2027.1"
    old = pay(claim(adm="2026-12-31", dis="2026-12-31", diagnosis="CKD", procedure="Haemodialysis", network=False), SENIOR)
    new = pay(claim(adm="2027-01-01", dis="2027-01-01", diagnosis="CKD", procedure="Haemodialysis", network=False), SENIOR)
    assert (old["claim_type"], old["copay"]["total_pct"], new["claim_type"], new["copay"]["total_pct"]) == ("inpatient", 20, "daycare", 30)


def test_invalid_admission_date_goes_to_an_officer():
    assert pay(claim(adm="not a date", dis="2027-01-03"), SMART)["decision"] == "query"


# Co-pay table from the brief, on ₹1,00,000 eligible
@pytest.mark.parametrize("policy,network,expected", [
    (SMART_60, True, 100000), (SMART_60, False, 85000), (SMART_61, True, 90000), (SMART_61, False, 75000),
    (SENIOR, True, 80000), (SENIOR, False, 70000), (FAMILY, True, 100000), (FAMILY, False, 85000)])
def test_copay_table(policy, network, expected):
    r = pay(claim(adm="2027-03-01", dis="2027-03-03", lines=(("Pharmacy", 100000),), network=network), {**policy, "sum_insured": 500000})
    assert r["payable_amount"] == expected and r["copay"]["total_pct"] <= 30


def test_client_example_and_old_rules_ignore_network():
    assert pay(claim(lines=(("Pharmacy", 50000),), network=False), SENIOR)["payable_amount"] == 35000
    assert pay(claim(adm="2026-12-01", dis="2026-12-03", lines=(("Pharmacy", 50000),), network=False), SENIOR)["payable_amount"] == 40000


def test_sum_insured_caps_the_amount_after_copay():
    """Clause 1.3: sum insured is the maximum amount payable. Co-pay is worked on the eligible bill, then the payment is capped."""
    r = pay(claim(adm="2027-03-01", dis="2027-03-03", lines=(("Pharmacy", 100000),), network=False), {**SENIOR, "sum_insured": 50000})
    assert r["payable_amount"] == 50000 and r["clauses"][-1] in ("CR-2027.2", "6.1", "1.3") and "1.3" in r["clauses"]


def test_cataract_limit_comes_before_copay():
    r = pay(claim(adm="2027-03-01", dis="2027-03-01", diagnosis="Cataract", procedure="Phaco with IOL", lines=(("Surgeon fees", 80000),), network=False), SENIOR)
    assert r["payable_amount"] == 21000


# Financial invariants over a grid of inputs
GRID = list(itertools.product((SMART_60, SMART_61, SENIOR, FAMILY), (True, False), ("2026-11-10", "2027-01-01"), ("2026-11-12", "2027-01-01", "2027-01-04"),
                              ((("Single room @ Rs 9000 x 2", 18000), ("Nursing", 4000), ("Pharmacy", 9000), ("Gloves", 300)), (("Pharmacy", 70000),))))


@pytest.mark.parametrize("policy,network,adm,dis,lines", GRID)
def test_financial_invariants(policy, network, adm, dis, lines):
    if dis < adm:
        return
    c = claim(adm=adm, dis=dis, lines=lines, network=network, procedure="Haemodialysis")
    a, b = pay(c, policy), pay(c, policy)
    billed = sum(x for _, x in lines)
    assert a == b
    assert 0 <= a["payable_amount"] <= min(billed, policy["sum_insured"])
    assert a["copay"]["total_pct"] <= (30 if a["rules_version"] == "2027.1" else 100)
    assert all(x["deduction"] + x["payable"] == pytest.approx(x["billed"]) and x["deduction"] >= 0 for x in a["lines"])
    assert rules.rupees(Decimal(str(sum(s["amount"] for s in a["steps"])))) == a["payable_amount"]
    if a["claim_type"] == "daycare":
        assert not any(x["clause"] in ("4.1", "4.2") for x in a["lines"])


# Duplicates need corroboration
def bill(hospital, number, patient, total=30000, admitted="2026-11-01", lines=4):
    items = [{"description": f"Item {i}", "amount": total / lines, "category": "pharmacy"} for i in range(lines)]
    b = {"hospital": hospital, "bill_number": number, "bill_key": assemble.bill_key(number), "patient_name": patient, "admission_date": admitted,
         "lines": items, "printed_total": total, "line_sum": total, "page_id": "p1"}
    return {**b, "fingerprint": assemble.fingerprint(b)}


def is_dup(a, b):
    return assemble.same_bill(b, a) and assemble.duplicate_evidence(a, assemble.index_row(b))[0]


def test_same_invoice_number_at_two_hospitals_is_not_a_duplicate():
    assert not is_dup(bill("Apollo Hospital", "INV-001", "Asha Rao"), bill("Fortis Hospital", "INV-001", "Vikram Shah", total=41000, admitted="2026-11-05"))


def test_same_package_for_two_patients_is_only_advice():
    a, b = bill("City Care", "CC/1", "Asha Rao"), bill("City Care", "CC/2", "Vikram Shah")
    assert a["fingerprint"] == b["fingerprint"] and not is_dup(a, b)
    record = {"bills": [a]}
    strong, weak = fraud.duplicate_split(record, [{"claim_id": "C1", **assemble.index_row(b)}])
    assert not strong and weak


def test_real_copies_are_still_caught():
    a = bill("City Care Hospital", "CC/77", "Asha Rao")
    assert is_dup(a, bill("CITY CARE HOSPITAL", "CC-77", "Mrs. Asha Rao"))
    assert is_dup(a, bill("City Care Hospital", "CC/99", "Asha Rao"))
    assert is_dup(a, bill("City Care Hospital", "CC/77", None))


def test_same_number_same_hospital_different_stay_and_total_is_not_a_duplicate():
    assert not is_dup(bill("City Care", "1001", "Asha Rao"), bill("City Care", "1001", None, total=9000, admitted="2026-05-01"))


def test_old_index_rows_without_new_fields_still_match_on_number():
    a = bill("City Care", "CC/77", "Asha Rao")
    assert assemble.duplicate_evidence(a, {"bill_key": "CC77", "fingerprint": None, "hospital": "City Care"})[0]


# Core reconciliation states
ITEM = {"reference": "R1", "amount": 35000}


@pytest.mark.parametrize("live,state", [
    ({"status": "DECIDED", "reference": "R1", "payable_amount": 35000.0}, "reconciled"),
    ({"status": "PROCESSING", "reference": "R1", "payable_amount": None}, "sent"),
    ({"status": "DECIDED", "reference": "R2", "payable_amount": 35000.0}, "mismatch"),
    ({"status": "DECIDED", "reference": "R1", "payable_amount": 30000.0}, "mismatch"),
    ({"status": "VOIDED", "reference": "R1", "payable_amount": 35000.0}, "needs_check")])
def test_reconcile_states(live, state):
    assert pipeline.reconcile(ITEM, live)[0] == state


# Hook over HTTP, with the queue and database replaced
@pytest.fixture
def hook_app(monkeypatch):
    sent = []

    async def fake_enqueue(claim_id, policy_number, source, files, network, actor):
        sent.append({"claim_id": claim_id, "files": files, "network": network})
        return {"_id": f"run{len(sent)}"}
    monkeypatch.setattr(hook, "enqueue", fake_enqueue)
    monkeypatch.setenv("EVAL_HOOK_ENABLED", "true")
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    app = FastAPI()
    app.include_router(hook.router)
    return TestClient(app, base_url="http://internal:8001"), sent


def test_hook_post_keeps_false_network_and_builds_public_https_url(hook_app):
    client, sent = hook_app
    r = client.post("/api/eval/claims", json={"claim_id": "X1", "policy_number": "P1", "files": ["https://h.example/a.pdf", "https://h.example/b.jpg?sig=1"], "network": False},
                    headers={"x-forwarded-proto": "https", "x-forwarded-host": "claims.example.in"})
    assert r.status_code == 200 and r.json() == {"status_url": "https://claims.example.in/api/eval/claims/run1"}
    assert sent[0]["network"] is False and [f["name"] for f in sent[0]["files"]] == ["a.pdf", "b.jpg"]


def test_hook_public_base_url_wins(hook_app, monkeypatch):
    client, _ = hook_app
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://claims.example.in/")
    assert client.post("/api/eval/claims", json={"claim_id": "X", "policy_number": "P", "files": ["https://h.example/a.pdf"], "network": True}).json()["status_url"] == "https://claims.example.in/api/eval/claims/run1"


def test_hook_off_and_bad_bodies(hook_app, monkeypatch):
    client, _ = hook_app
    assert client.post("/api/eval/claims", json={"claim_id": "X", "policy_number": "P", "files": []}).status_code == 422
    monkeypatch.setenv("EVAL_HOOK_ENABLED", "false")
    assert client.post("/api/eval/claims", json={"claim_id": "X", "policy_number": "P", "files": ["https://h.example/a.pdf"]}).status_code == 404


@pytest.mark.parametrize("status,ready", [("queued", False), ("processing", False), ("failed", False), ("ready", True), ("decided", True)])
def test_hook_status_shapes(hook_app, monkeypatch, status, ready):
    client, _ = hook_app
    names = ("patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed")
    doc = {"_id": "run1", "status": status, "record": {"fields": {n: {"value": 1000 if n == "total_billed" else n} for n in names}},
           "signals": [], "result": {"decision": "partial", "payable_amount": 35000, "claim_type": "daycare"}}

    class FakeClaims:
        async def find_one(self, q):
            return doc if q["_id"] == "run1" else None
    monkeypatch.setattr(hook, "db", type("D", (), {"claims": FakeClaims()})())
    body = client.get("/api/eval/claims/run1").json()
    assert body["status"] == ("ready" if ready else status)
    if ready:
        assert set(body) == {"status", "result"} and set(body["result"]) == {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
        assert isinstance(body["result"]["payable_amount"], int) and isinstance(body["result"]["fields"]["total_billed"], (int, float))
    else:
        assert set(body) == {"status"}
    assert client.get("/api/eval/claims/nope").status_code == 404


def test_processing_date_does_not_pick_rules():
    assert rules.ruleset_for(date(2026, 12, 31)).version == "2026.1" and rules.ruleset_for(date(2027, 1, 1)).version == "2027.1"
