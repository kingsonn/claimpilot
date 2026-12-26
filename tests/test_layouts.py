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
    return {"id": f"p{index}", "index": index, "words": list(words), "data": {"doc_type": "bill", "bill_number": "B1", "bill_date": None, "hospital": "H", "admission_date": None, "room_type": None, "patient_name": None, "diagnosis": None, "procedure": None, "doctor": None, "room_days": None,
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
