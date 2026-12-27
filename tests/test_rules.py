"""The change request and the policy wording, in rupees. Expected values are worked out by hand."""
from datetime import date

import pytest

from copilot import rules

SMART = {"plan": "SMART", "sum_insured": 500000, "dob": "1980-01-01", "age": 46, "start_date": "2022-01-01"}
SMART_61 = {**SMART, "dob": "1965-01-01", "age": 61}
SENIOR = {**SMART, "plan": "SENIOR", "dob": "1955-01-01", "age": 71}
FAMILY = {**SMART, "plan": "FAMILY"}


def claim(adm="2027-01-10", dis="2027-01-12", lines=(("Pharmacy", 50000),), **k):
    return {"admission_date": adm, "discharge_date": dis, "diagnosis": "Dengue fever", "procedure": None, "is_accident": False, "discharge_text": "", "network": True,
            "lines": [{"description": d, "amount": a, "category": "other"} for d, a in lines], **k}


def pay(c, p):
    return rules.adjudicate(c, p)


def test_client_example_senior_non_network_is_capped_at_30():
    r = pay(claim(network=False), SENIOR)
    assert (r["payable_amount"], r["copay"]["total_pct"], r["copay"]["capped"]) == (35000, 30, True)


@pytest.mark.parametrize("policy,network,expected", [(SMART, True, 50000), (SMART, False, 42500), (SMART_61, True, 45000), (SMART_61, False, 37500), (SENIOR, True, 40000), (FAMILY, False, 42500)])
def test_copay_table_2027(policy, network, expected):
    assert pay(claim(network=network), policy)["payable_amount"] == expected


@pytest.mark.parametrize("adm,expected,version", [("2026-12-31", 40000, "2026.1"), ("2027-01-01", 35000, "2027.1")])
def test_cut_off_date_non_network(adm, expected, version):
    r = pay(claim(adm=adm, dis="2027-01-04", network=False), SENIOR)
    assert (r["payable_amount"], r["rules_version"]) == (expected, version)


@pytest.mark.parametrize("adm,claim_type,expected", [("2026-12-31", "inpatient", 6000), ("2027-01-01", "daycare", 12000)])
def test_cut_off_date_day_care(adm, claim_type, expected):
    r = pay(claim(adm=adm, dis=adm, lines=(("Room rent", 10000), ("Nursing charges", 2000)), room_rate=10000, room_days=1), SMART)
    assert (r["claim_type"], r["payable_amount"]) == (claim_type, expected)


@pytest.mark.parametrize("text,dis,expected", [("Day care procedure", "2027-01-11", "daycare"), ("done as DAY-CARE", "2027-01-11", "daycare"), ("daycare unit", "2027-01-11", "daycare"), ("", "2027-01-10", "daycare"),
                                               ("Admitted to ward", "2027-01-11", "inpatient"), ("This was not a day care case", "2027-01-12", "inpatient")])
def test_day_care_detection(text, dis, expected):
    assert pay(claim(dis=dis, discharge_text=text), SMART)["claim_type"] == expected


def test_day_care_keeps_non_payables_cataract_limit_waiting_and_copay():
    lines = (("Surgeon fees", 60000), ("Gloves", 500))
    day = {"dis": "2027-01-10", "diagnosis": "Cataract", "procedure": "Phacoemulsification with IOL"}
    assert pay(claim(lines=lines, **day), SMART)["payable_amount"] == 40000
    assert pay(claim(lines=lines, network=False, **day), SENIOR)["payable_amount"] == 21000
    assert pay(claim(lines=(("Pharmacy", 1000), ("Gloves", 500)), **day), SMART)["payable_amount"] == 1000
    waiting = pay(claim(lines=lines, **day), {**SMART, "start_date": "2026-01-01"})
    assert (waiting["decision"], waiting["payable_amount"], waiting["clauses"]) == ("reject", 0, ["3.2"])


def test_unknown_network_asks_officer_only_from_2027():
    assert pay(claim(network=None), SMART)["decision"] == "query"
    assert pay(claim(adm="2026-12-30", network=None), SMART)["decision"] == "approve"


def test_room_rent_proportion_spares_pharmacy():
    r = pay(claim(adm="2026-11-01", dis="2026-11-03", room_rate=10000, room_days=2, lines=(("Room rent", 20000), ("Surgeon fees", 30000), ("Pharmacy", 4000))), SMART)
    assert [x["payable"] for x in r["lines"]] == [10000, 15000, 4000]
    assert r["clauses"] == ["4.1", "4.2"]


def test_icu_has_its_own_limit():
    c = claim(room_rate=9000, room_days=2, lines=(("Room rent", 18000),))
    c["lines"][0]["category"] = "icu"
    assert pay(c, SMART)["payable_amount"] == 18000


@pytest.mark.parametrize("adm,diagnosis,start,expected", [("2027-01-30", "Typhoid", "2027-01-01", 0), ("2027-01-31", "Typhoid", "2027-01-01", 50000), ("2027-01-10", "Fracture of radius", "2027-01-01", 50000),
                                                          ("2027-01-10", "Renal calculus", "2025-01-11", 0), ("2027-01-11", "Renal calculus", "2025-01-11", 50000)])
def test_waiting_period_edges(adm, diagnosis, start, expected):
    assert pay(claim(adm=adm, dis="2027-02-02", diagnosis=diagnosis), {**SMART, "start_date": start})["payable_amount"] == expected


def test_age_copay_uses_age_on_admission_day():
    policy = {**SMART, "dob": "1966-01-11", "age": 61}
    assert pay(claim(adm="2027-01-10"), policy)["payable_amount"] == 50000
    assert pay(claim(adm="2027-01-11"), policy)["payable_amount"] == 45000


def test_ai_may_only_name_a_condition_never_an_amount():
    c = claim(interpretation={"waiting_condition": "kidney stones", "non_payable": {}})
    assert pay(c, {**SMART, "start_date": "2026-01-01"})["clauses"] == ["3.2"]


def test_ruleset_order():
    assert rules.ruleset_for(date(2026, 12, 31)).version == "2026.1"
    assert rules.ruleset_for(date(2027, 1, 1)).version == "2027.1"


def test_simulator_with_today_values_changes_nothing():
    same = {"non_network_copay_pct": 15.0, "copay_cap_pct": 30.0, "specific_wait_months": 24, "plans": {"SENIOR": {"copay_pct": 20.0}}}
    for old in rules.RULESETS:
        c = claim(adm=max(old.effective_from, date(2026, 11, 1)).isoformat(), dis="2027-01-04", network=False)
        assert rules.adjudicate(c, SENIOR, rules.what_if(old, same))["payable_amount"] == rules.adjudicate(c, SENIOR, old)["payable_amount"]


def test_claim_type_is_in_the_reason_for_the_2027_rules():
    assert pay(claim(dis="2027-01-10"), SMART)["reasons"][0].startswith("Day-care claim")
    assert "CR-2027.1" in pay(claim(dis="2027-01-10"), SMART)["clauses"]
    assert pay(claim(), SMART)["reasons"][0] == "In-patient claim"


def test_hospital_discount_is_shared_and_never_paid_out():
    r = pay(claim(discount=5000), SENIOR)
    assert r["payable_amount"] == 36000
    assert any("hospital discount" in x for x in r["reasons"])


@pytest.mark.parametrize("printed,stay,iso", [("30/12/26", True, "2026-12-30"), ("05.04.2027", True, "2027-04-05"), ("02-Apr-2027", True, "2027-04-02"), ("1926-12-30", True, "2026-12-30"), ("2027-01-01", True, "2027-01-01"),
                                              ("05/05/1938", False, "1938-05-05"), ("1938-05-05", False, "1938-05-05"), ("05/05/38", False, "1938-05-05"), ("unclear", True, "unclear"), (None, True, None)])
def test_dates_as_printed_become_one_form(printed, stay, iso):
    from copilot.rules import iso_date
    assert iso_date(printed, stay) == iso


def test_an_admission_date_older_than_every_rulebook_asks_an_officer():
    from copilot.rules import adjudicate
    out = adjudicate({"admission_date": "1926-12-30", "discharge_date": "1927-01-03", "diagnosis": "Fever", "lines": [{"description": "Pharmacy", "amount": 900, "category": "pharmacy"}]},
                     {"plan": "SMART", "sum_insured": 500000, "dob": "1980-01-01", "start_date": "2024-01-01", "age": 46})
    assert out["decision"] == "query" and "1926" in out["queries"][-1]
