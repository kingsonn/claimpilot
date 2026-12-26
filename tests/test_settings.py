"""Admin approval share and the handwriting score."""
from decimal import Decimal

from copilot import handwriting, rules
from tests.test_rules import SMART, claim

NON_PAYABLE = (("Pharmacy", 49000), ("Admission kit", 1000))


def test_the_share_only_changes_the_label_never_the_amount():
    c = claim(lines=NON_PAYABLE)
    loose, strict = rules.adjudicate(c, SMART), rules.adjudicate(c, SMART, approve_ratio=Decimal(1))
    assert loose["payable_amount"] == strict["payable_amount"] < 50000
    assert (loose["decision"], strict["decision"]) == ("approve", "partial")


def test_full_payment_is_approve_at_every_share():
    for share in ("0.5", "0.95", "1"):
        assert rules.adjudicate(claim(), SMART, approve_ratio=Decimal(share))["decision"] == "approve"


TRUTH = {"text": "Rx Tab Dolo 650 twice daily", "fields": {"patient_name": "Mrs. Sunita Devi", "admission_date": "04/10/2026", "printed_total": "12,500", "diagnosis": "Dengue fever"}}


def test_handwriting_score_marks_right_wrong_and_missed():
    read = {"full_text": "Rx Tab Dolo 650 twice dialy", "patient_name": "SUNITA DEVI", "admission_date": "2026-10-04", "printed_total": 12000, "diagnosis": None}
    s = handwriting.score(TRUTH, read)
    assert {f["key"]: f["result"] for f in s["fields"]} == {"patient_name": "right", "admission_date": "right", "printed_total": "wrong", "diagnosis": "missed"}
    assert (s["fields_right"], s["fields_checked"]) == (2, 4)
    assert 0.9 < s["text_accuracy"] < 1


def test_handwriting_score_with_only_text_and_a_blank_reading():
    s = handwriting.score({"text": "abc", "fields": {}}, {"full_text": ""})
    assert (s["text_accuracy"], s["fields_checked"]) == (0.0, 0)
