"""Bills with several number columns, page totals, discounts and tax. Word boxes are [left, top, right, bottom]."""
import pytest

from copilot import assemble, fraud
from copilot.pages import read_number, row_amount


@pytest.mark.parametrize("text,value", [("9,000.00", 9000), ("9.000.00", 9000), ("12,500:00", 12500), ("18,300/-", 18300), ("7,700/", 7700), ("₹ 1,39,300.50", 139300.5), ("- 2,500.00", 2500), ("250", 250),
                                        ("45.5", 45.5), ("0%", None), ("9993A", None), ("Rs 3,000", 3000)])
def test_numbers_the_way_the_second_reader_sees_them(text, value):
    assert read_number(text) == value


def word(text, left, y, width=0.06):
    return {"text": text, "box": [left, y, left + width, y + 0.02]}


ROOM = [word("Room rent", 0.1, 0.2, 0.2), word("3", 0.6, 0.2, 0.01), word("3,000.00", 0.7, 0.2), word("9,000.00", 0.88, 0.2)]


def test_the_line_amount_is_the_last_column():
    assert row_amount(ROOM, "Room rent") == 9000
    assert row_amount(ROOM, "Room rent", 9000) == 9000
    assert row_amount(ROOM, "Room rent", 8000) == 9000


def page(index, items, total, words=()):
    return {"id": f"p{index}", "index": index, "words": list(words), "data": {"doc_type": "bill", "bill_number": "B1", "bill_date": None, "hospital": "H", "admission_date": None, "room_type": None, "patient_name": None, "discharge_date": None, "policy_number": None, "age": None, "is_accident": False, "day_care_phrase": None, "confidence": 1, "diagnosis": None, "procedure": None, "doctor": None, "room_days": None,
            "room_rate_per_day": None, "printed_total": total, "full_text": "", "english_translation": None, "tamper_signs": None, "line_items": [{"description": d, "amount": a, "category": "other"} for d, a in items]}}


def bill(*pages):
    return assemble._bill(list(pages))


def test_grand_total_wins_over_a_page_total_in_any_page_order():
    one, two = page(0, [("a", 100)], 100), page(1, [("b", 50)], 150)
    assert bill(one, two)["printed_total"] == bill(two, one)["printed_total"] == 150


@pytest.mark.parametrize("label,printed,kind", [("Less: hospital discount", 900, "discount"), ("Advance received", 900, "advance"), ("CGST", 1100, "tax")])
def test_a_gap_that_a_row_explains_is_not_a_fraud_signal(label, printed, kind):
    b = bill(page(0, [("a", 1000)], printed, [word(label, 0.1, 0.5, 0.2), word("100.00", 0.88, 0.5)]))
    assert b["adjusted"] == {kind: 100} and not fraud._totals({"bills": [b]})


def test_a_discount_row_does_not_hide_a_changed_total():
    b = bill(page(0, [("a", 1000)], 5000, [word("Discount", 0.1, 0.5, 0.2), word("100.00", 0.88, 0.5)]))
    assert b["adjusted"] == {} and fraud._totals({"bills": [b]})[0]["flag"] == "total_mismatch"


def numbered(p, number):
    p["data"]["bill_number"] = number
    return p


def test_a_page_without_a_bill_number_joins_the_bill_it_completes():
    first, second = page(0, [("a", 100)], 100), numbered(page(1, [("b", 50)], 150), None)
    assert [len(g) for g in assemble._bills([second, first])[0]] == [2]


def test_two_separate_bills_stay_separate():
    one, two = page(0, [("a", 100)], 100), numbered(page(1, [("b", 50)], 50), "B2")
    assert [len(g) for g in assemble._bills([one, two])[0]] == [1, 1]
    changed = numbered(page(1, [("b", 50)], 90), "B2")
    assert [len(g) for g in assemble._bills([one, changed])[0]] == [1, 1]


def test_two_clearly_different_bills_never_join_even_if_the_sums_fit():
    one, two = numbered(page(0, [("a", 100)], 150), "INV-1001"), numbered(page(1, [("b", 50)], 50), "PH/77")
    assert [len(g) for g in assemble._bills([one, two])[0]] == [1, 1]


def test_a_rate_read_as_the_amount_is_not_confirmed():
    assert row_amount(ROOM, "Room rent", 3000) == 9000


def test_small_bills_are_copies_only_for_the_same_patient():
    def small(name):
        p = page(0, [("Dialysis package", 4000)], 4000)
        p["data"].update(patient_name=name, admission_date="2027-01-05", bill_number=None)
        return bill(p)
    assert assemble.same_bill(small("Asha Rao"), small("Asha Rao"))
    assert not assemble.same_bill(small("Asha Rao"), small("Ravi Das"))


def test_every_date_problem_is_listed():
    p = page(0, [("a", 1)], 1)
    p["data"].update(admission_date="2027-01-10", discharge_date="2027-01-08", dob=None, bill_date="2027-01-02")
    detail = fraud._dates([p], {})[0]["detail"]
    assert "Discharge" in detail and "Bill dated" in detail


def rows_seen(*pairs):
    return [w for i, (label, amount) in enumerate(pairs) for w in (word(label, 0.1, 0.2 + i * 0.05, 0.2), word(amount, 0.88, 0.2 + i * 0.05))]


def test_a_bill_that_adds_up_outweighs_one_misread_digit():
    b = bill(page(0, [("Room", 30000), ("Pharmacy", 500)], 30500, rows_seen(("Room", "3,006.00"), ("Pharmacy", "500.00"))))
    assert all(x["verified"] for x in b["lines"])


def test_swapped_rows_are_still_doubted_although_the_bill_adds_up():
    b = bill(page(0, [("Room", 500), ("Pharmacy", 30000)], 30500, rows_seen(("Room", "30,000.00"), ("Pharmacy", "500.00"))))
    assert not any(x["verified"] for x in b["lines"])


def test_a_misread_digit_is_doubted_when_the_bill_does_not_add_up():
    b = bill(page(0, [("Room", 30000), ("Pharmacy", 500)], 90500, rows_seen(("Room", "3,006.00"), ("Pharmacy", "500.00"))))
    assert [x["verified"] for x in b["lines"]] == [False, True]


def test_an_invented_bill_that_adds_up_still_goes_to_an_officer():
    p = page(0, [("Surgical gloves", 2960), ("Lab", 160)], 3120, [word("00091", 0.1, 0.2), word("5666", 0.5, 0.4)])
    assert assemble.doubtful(assemble.assemble([p])) == ["Surgical gloves", "Lab"]


def test_one_unread_row_on_an_otherwise_confirmed_bill_is_only_a_note():
    p = page(0, [("Room", 30000), ("Pharmacy", 500)], 30500, rows_seen(("Room", "30,000.00")))
    assert assemble.doubtful(assemble.assemble([p])) == []
