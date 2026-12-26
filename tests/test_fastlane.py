"""Fast lane: only claims with nothing unclear, and never without the officer."""
from datetime import date

from copilot import fastlane
from copilot.pipeline import policy_year


def clean():
    field = {"value": "x", "agree": 2, "of": 2}
    out = {"result": {"decision": "approve", "billed_from_lines": 50000, "notes": [], "lines": [{"verified": True, "category": "room"}]}, "signals": [], "cleared_signals": [], "advice": [],
           "missing_papers": [], "record": {"fields": {k: dict(field) for k in fastlane.AGREE}}}
    cid = next(f"c{i}" for i in range(50) if not fastlane.picked_for_full_check(f"c{i}"))
    return {"_id": cid, "corrections": {}}, out, [{"data": {"confidence": 0.95}}]


def test_clean_claim_goes_in():
    assert fastlane.blocks(*clean()) == []
    claim, out, rows = clean()
    out["missing_papers"].append({"key": "lab"})
    assert fastlane.blocks(claim, out, rows) == []


def test_each_doubt_keeps_it_out():
    changes = [lambda c, o, p: o["result"].update(decision="query"), lambda c, o, p: o["result"].update(decision="reject"), lambda c, o, p: o["signals"].append({"flag": "duplicate_bill"}),
               lambda c, o, p: o["cleared_signals"].append({"flag": "total_mismatch"}), lambda c, o, p: o["advice"].append("read me"), lambda c, o, p: o["result"].update(billed_from_lines=100001),
               lambda c, o, p: o["result"]["lines"][0].update(verified=False), lambda c, o, p: o["result"]["lines"][0].update(category="other"), lambda c, o, p: o["record"]["fields"]["patient_name"].update(agree=1),
               lambda c, o, p: o["record"]["fields"]["diagnosis"].update(value=None), lambda c, o, p: p[0]["data"].update(confidence=0.5), lambda c, o, p: o["missing_papers"].append({"key": "id"}),
               lambda c, o, p: c["corrections"].update(line_0="5"), lambda c, o, p: o["result"]["notes"].append("confirm")]
    for change in changes:
        case = clean()
        change(*case)
        assert len(fastlane.blocks(*case)) == 1


def test_one_in_twenty_is_held_back_and_the_pick_is_stable():
    picked = [i for i in range(4000) if fastlane.picked_for_full_check(str(i))]
    assert 140 < len(picked) < 260
    assert all(fastlane.picked_for_full_check(str(i)) for i in picked)


def test_policy_year_runs_from_the_start_date():
    assert policy_year(date(2024, 7, 10), date(2026, 7, 9)) == (date(2025, 7, 10), date(2026, 7, 10))
    assert policy_year(date(2024, 7, 10), date(2026, 7, 10)) == (date(2026, 7, 10), date(2027, 7, 10))
    assert policy_year(date(2024, 7, 10), date(2024, 7, 1)) is None
