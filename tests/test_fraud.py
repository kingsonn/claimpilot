"""Fraud signals, merging and the fixed contracts around them."""
from copilot import assemble, clauses, fraud, pages
from copilot.rules import inr

POLICY = {"plan": "SMART", "policy_number": "STH1", "member_name": "Geeta Menon", "dob": "1974-03-09", "age": 52}
BLANK = dict.fromkeys(["hospital", "patient_name", "age", "sex", "dob", "policy_number", "plan", "bill_number", "bill_date", "document_date", "admission_date", "discharge_date", "diagnosis", "procedure", "doctor",
                       "room_type", "room_rate_per_day", "room_days", "printed_total", "day_care_phrase", "english_translation", "tamper_signs"])


def page(i, doc, **k):
    return {"id": f"p{i}", "index": i, "words": [], "data": {**BLANK, "doc_type": doc, "line_items": [], "is_accident": False, "language": "english", "handwritten": False, "full_text": "", "confidence": 1, "patient_name": "Geeta Menon", **k}}


def bill(i=0, total=300, **k):
    return page(i, "bill", bill_number="A/1", admission_date="2026-11-01", discharge_date="2026-11-03", printed_total=total,
                line_items=[{"description": "Pharmacy", "amount": 100, "category": "pharmacy"}, {"description": "Diagnostics", "amount": 200, "category": "diagnostics"}], **k)


def flags(ps, matches=()):
    record = assemble.assemble(ps)
    return [s["flag"] for s in fraud.detect(record, ps, POLICY, list(matches))[0]]


def test_clean_claim_has_no_flags():
    assert flags([bill(), page(1, "discharge", age=52, admission_date="2026-11-01", discharge_date="2026-11-03")]) == []


def test_each_planted_fraud():
    assert flags([bill(total=900)]) == ["total_mismatch"]
    assert flags([bill(), page(1, "discharge", patient_name="Rekha Rao")]) == ["name_age_mismatch"]
    assert flags([bill(), page(1, "discharge", age=37)]) == ["name_age_mismatch"]
    assert flags([{**bill(), "data": {**bill()["data"], "discharge_date": "2026-10-30"}}]) == ["impossible_dates"]
    assert flags([bill()], [{"claim_id": "C9", "bill_number": "A/1", "bill_key": "A1", "fingerprint": None}]) == ["duplicate_bill"]


def test_small_name_and_age_differences_are_not_fraud():
    assert flags([bill(), page(1, "prescription", patient_name="Mrs. MENON GEETA"), page(2, "discharge", age=53)]) == []


def test_repeated_page_is_counted_once():
    record = assemble.assemble([bill(0), bill(1)])
    assert record["fields"]["total_billed"]["value"] == 300 and record["repeated_pages"] == [1]


def test_renumbered_copy_of_a_bill_is_still_the_same_bill():
    a = {"bill_key": "A1", "fingerprint": "x"}
    assert assemble.same_bill(a, {"bill_key": "B2", "fingerprint": "x"}) and not assemble.same_bill(a, {"bill_key": "B2", "fingerprint": "y"})


def test_positional_reading_fixes_shifted_rows():
    words = [{"text": "Pharmacy", "box": [.1, .10, .2, .12]}, {"text": "100.00", "box": [.8, .10, .9, .12]}, {"text": "Diagnostics", "box": [.1, .20, .2, .22]}, {"text": "200.00", "box": [.8, .20, .9, .22]}]
    p = bill()
    p["words"] = words
    p["data"]["line_items"][0]["amount"] = 200
    record = assemble.assemble([p])
    assert [x["amount"] for x in record["lines"]] == [100, 200] and all(x["verified"] for x in record["lines"])
    assert pages.row_amount(words, "Diagnostics") == 200


def test_quotes_must_exist_in_the_policy():
    assert clauses.quote_is_real("SMART", "5.1", "admission kit, toiletries")
    assert not clauses.quote_is_real("SMART", "5.1", "all medicines are excluded")


def test_indian_number_format():
    assert (inr(1234567), inr(35000), inr(999)) == ("12,34,567", "35,000", "999")
