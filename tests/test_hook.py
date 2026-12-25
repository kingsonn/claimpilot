"""The test hook contract is fixed by the brief, so its exact shape is pinned here."""
from copilot.fraud import LABELS
from copilot.hook import hook_result
from copilot.papers import CORRECTED


def test_hook_result_shape():
    names = ("patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed", "hospital")
    claim = {"record": {"fields": {n: {"value": n} for n in names}}, "signals": [{"flag": "duplicate_bill"}], "result": {"decision": "query", "payable_amount": 5, "claim_type": "daycare", "lines": []}}
    out = hook_result(claim)
    assert set(out) == {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
    assert set(out["fields"]) == {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}
    assert out["fraud_flags"] == ["duplicate_bill"]


def test_text_aimed_at_the_computer_is_not_sent_as_a_client_fraud_flag():
    names = ("patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed")
    claim = {"record": {"fields": {n: {"value": n} for n in names}}, "signals": [{"flag": "computer_text"}, {"flag": "total_mismatch"}], "result": {"decision": "query", "payable_amount": 5, "claim_type": "inpatient"}}
    assert hook_result(claim)["fraud_flags"] == ["total_mismatch"]


def test_every_signal_has_a_neutral_letter_text():
    assert set(CORRECTED) == {*LABELS, "computer_text"}
    words = " ".join(t for pair in CORRECTED.values() for both in pair for t in both).lower()
    assert not any(w in words for w in ("fraud", "duplicate", "another claim", "धोखा"))
