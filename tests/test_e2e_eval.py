"""The public-hook evaluator must fail loudly on wrong answers, bad schemas and bad status URLs."""
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import e2e_hook  # noqa: E402

REAL_CLIENT = httpx.Client

BASE = "https://claims.example.in"
WANT = {"decision": "partial", "payable_amount": 27200, "claim_type": "inpatient", "fraud_flags": [], "patient_name": "Asha Rao",
        "admission_date": "2027-01-10", "discharge_date": "2027-01-13", "diagnosis": "Dengue fever", "total_billed": 34000}


def ready(**over):
    result = {"decision": "partial", "payable_amount": 27200, "claim_type": "inpatient", "fraud_flags": [],
              "fields": {k: WANT[k] for k in ("patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed")}}
    result.update(over)
    return {"status": "ready", "result": result}


@pytest.mark.parametrize("url,err", [
    (f"{BASE}/api/eval/claims/abc123", False), ("http://claims.example.in/api/eval/claims/abc", True), ("https://localhost/api/eval/claims/abc", True),
    ("http://127.0.0.1:8001/api/eval/claims/abc", True), ("https://10.0.0.5/api/eval/claims/abc", True), ("/api/eval/claims/abc", True),
    ("not a url", True), ("https://evil.example.com/api/eval/claims/abc", True), (f"{BASE}/api/other/abc", True), (None, True)])
def test_status_url_checks(url, err):
    assert (e2e_hook.status_url_error(url, BASE) is not None) == err


def test_local_url_only_with_explicit_flag():
    assert e2e_hook.status_url_error("http://localhost:8001/api/eval/claims/a1", "http://localhost:8001", allow_local=True) is None
    assert e2e_hook.status_url_error("http://localhost:8001/api/eval/claims/a1", "http://localhost:8001") is not None


def test_right_answer_is_fully_right():
    assert e2e_hook.judge(ready(), WANT)["ok"]


@pytest.mark.parametrize("body,part", [
    (ready(payable_amount=27000), "payable"), (ready(decision="approve"), "decision"), (ready(claim_type="daycare"), "claim_type"),
    (ready(fraud_flags=["total_mismatch"]), "fraud_flags"), (ready(payable_amount="27200"), "schema"), (ready(extra=1), "schema"),
    ({"status": "ready", "result": {**ready()["result"], "fields": {**ready()["result"]["fields"], "diagnosis": "Typhoid"}}}, "fields"),
    ({"status": "ready", "result": {**ready()["result"], "fields": {"patient_name": "Asha Rao"}}}, "schema"),
    ({**ready(), "debug": True}, "schema")])
def test_any_wrong_part_fails(body, part):
    j = e2e_hook.judge(body, WANT)
    assert not j["ok"] and not j["parts"][part]


def fake_server(answer, status_url=f"{BASE}/api/eval/claims/run1"):
    def handler(req: httpx.Request):
        if req.method == "POST":
            return httpx.Response(200, json={"status_url": status_url})
        if req.url.path.endswith("/timing"):
            return httpx.Response(200, json={"stage_ms": {"total": 1000}, "queue_wait_s": 0.5})
        if req.url.path == "/api/version":
            return httpx.Response(200, json={"commit": "abc"})
        return httpx.Response(200, json=answer)
    return lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler))


@pytest.fixture
def one_case(monkeypatch, tmp_path):
    monkeypatch.setattr(e2e_hook, "ROOT", tmp_path)
    case = {"claim_id": "CR-03", "policy_number": "P1", "files": ["a.pdf"], "network": False}
    monkeypatch.setattr(e2e_hook, "load", lambda name: ("change_request_cases", [case], {"CR-03": WANT}))
    monkeypatch.setattr(e2e_hook.time, "sleep", lambda s: None)


@pytest.mark.parametrize("mode", [[], ["--sequential"]])
def test_strict_passes_a_right_server(monkeypatch, one_case, mode):
    monkeypatch.setattr(e2e_hook.httpx, "Client", fake_server(ready()))
    assert e2e_hook.main(["--base", BASE, "--strict", "--tag", "unit", *mode]) == 0


@pytest.mark.parametrize("answer,url", [
    (ready(payable_amount=1), f"{BASE}/api/eval/claims/run1"), (ready(extra=True), f"{BASE}/api/eval/claims/run1"),
    ({"status": "failed"}, f"{BASE}/api/eval/claims/run1"), ({"status": "weird"}, f"{BASE}/api/eval/claims/run1"),
    (ready(), "http://localhost:8001/api/eval/claims/run1")])
def test_strict_fails_a_wrong_server(monkeypatch, one_case, answer, url):
    monkeypatch.setattr(e2e_hook.httpx, "Client", fake_server(answer, url))
    assert e2e_hook.main(["--base", BASE, "--strict", "--tag", "unit"]) == 1
    assert e2e_hook.main(["--base", BASE, "--tag", "unit"]) == 0


def test_unfinished_claim_fails_strict(monkeypatch, one_case):
    monkeypatch.setattr(e2e_hook.httpx, "Client", fake_server({"status": "processing"}))
    assert e2e_hook.main(["--base", BASE, "--strict", "--timeout", "0", "--tag", "unit"]) == 1


@pytest.mark.parametrize("a,b,want", [
    ("राहुल शर्मा", "सीमा देवी", False), ("राहुल शर्मा", "राहुल शर्मा", True),
    ("बुखार", "बुखार", True), ("ताप", "तापमान", False), ("राम Rao", "राम-RAO", True),
    ("राम", "रम", False), (None, "None", False), (None, "", True), ("?", "!", False),
    ("A. Rao", "a rao", True), ("₹1,23,456.00", 123456, True), ("-10", 10, False)])
def test_unicode_fields(a, b, want):
    assert e2e_hook.same(a, b) == want


def test_timing_only_and_failures():
    rows = [{"scored": False, "status": "ready", "schema_errors": [], "total_s": t, "ok": True}
            for t in [21.8, 27.9, 40.2]]
    report = e2e_hook.summarise(rows, {})
    assert report["finished"] == report["schema_valid"] == 3
    assert report["problems"] == report["fully_right"] == report["scored"] == 0
    assert report["payable_exact"] is None and report["latency_s"]["p50"] == 27.9
    rows.extend([{"error": "did not finish in time"}, {"error": "processing failed"}])
    report = e2e_hook.summarise(rows, {})
    assert report["problems"] == 2 and report["failed"] == report["timed_out"] == 1


@pytest.mark.parametrize("answer", [[], {"status": []}, ready(fraud_flags=[{}]), ready(fraud_flags="x"),
                                     ready(decision=[]), ready(claim_type={}), ready(payable_amount=-1)])
def test_malformed_response_fails_without_losing_report(monkeypatch, one_case, answer):
    monkeypatch.setattr(e2e_hook.httpx, "Client", fake_server(answer))
    assert e2e_hook.main(["--base", BASE, "--strict", "--sequential"]) == 1


@pytest.mark.parametrize("base", ["https://claims.example.in:9443", "https://user@claims.example.in", "https://other.example.in"])
def test_even_local_mode_keeps_the_origin(base):
    assert e2e_hook.status_url_error(base + "/api/eval/claims/run", BASE, True)


def test_separate_false_approval_cost_and_missing_field_denominators():
    row = e2e_hook.judge(ready(decision="approve"), WANT)
    row["timing"] = {"estimated_cost_inr": 1.34}
    report = e2e_hook.summarise([row, {"error": "did not finish in time"}], {})
    assert report["false_approvals"] == report["expected_non_approvals_scored"] == 1
    assert report["false_approval_rate"] == 1
    assert report["estimated_inr_per_measured_claim"] == 1.34
    assert report["claims_with_cost"] == 1
    assert report["field_micro_f1"] == 0.6667
    assert report["field_accuracy"] == 0.5
    missing = e2e_hook.judge(ready(fields={"diagnosis": "Dengue fever"}), WANT)
    assert e2e_hook.summarise([missing], {})["field_micro_f1"] == 0.3333


@pytest.mark.parametrize("dataset,size", [("gold", 20), ("change", 16), ("latency", 3), ("blind_cases", 12),
                                          *[(f"blind_cases_{i}", 8) for i in range(2, 6)]])
def test_all_public_suite_manifests(dataset, size):
    folder, index, wanted = e2e_hook.load(dataset)
    assert len(index) == len(wanted) == size
    assert {c["claim_id"] for c in index} == set(wanted)
    for case in index:
        assert case["files"] and case["policy_number"]
        assert all((e2e_hook.ROOT / "data" / folder / case["claim_id"] / f).is_file() for f in case["files"])
        expected = wanted[case["claim_id"]]
        if dataset == "latency":
            assert expected is None
        else:
            assert expected["decision"] in e2e_hook.DECISIONS
            assert expected["claim_type"] in e2e_hook.TYPES
            assert set(expected["fraud_flags"]) <= e2e_hook.FLAGS
            assert e2e_hook.FIELD_KEYS <= expected.keys()
