"""The test hook contract is fixed by the brief, so its exact shape is pinned here."""
from copilot.assist import ASK_FOR
from copilot.fraud import LABELS
from copilot.hook import hook_result


def test_hook_result_shape():
    names = ("patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed", "hospital")
    claim = {"record": {"fields": {n: {"value": n} for n in names}}, "signals": [{"flag": "duplicate_bill"}], "result": {"decision": "query", "payable_amount": 5, "claim_type": "daycare", "lines": []}}
    out = hook_result(claim)
    assert set(out) == {"decision", "payable_amount", "claim_type", "fields", "fraud_flags"}
    assert set(out["fields"]) == {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}
    assert out["fraud_flags"] == ["duplicate_bill"]


def test_every_signal_has_a_neutral_letter_text():
    assert set(ASK_FOR) == set(LABELS)
    assert not any("fraud" in t.lower() or "claim" in t.lower() for t in ASK_FOR.values())
