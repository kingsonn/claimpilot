"""Day-care procedure context: performed, planned, cancelled, not done, history, and papers that disagree. Expected outcomes written by hand."""
import pytest

from copilot import rules
from tests.test_rules import SMART, claim

DONE, ASK = "approve", "query"
PHRASES = [
    ("Dialysis performed", DONE), ("Scheduled for dialysis", ASK), ("Dialysis not done", ASK), ("Dialysis was not performed", ASK),
    ("Dialysis cancelled due to instability", ASK), ("Chemotherapy not administered", ASK), ("Endoscopy ruled out", ASK), ("Patient refused dialysis", ASK),
    ("Previous history of dialysis", ASK), ("History of dialysis", ASK), ("Dialysis planned next week", ASK), ("No complications after dialysis", DONE),
    ("Dialysis performed without complications", DONE), ("No bleeding following endoscopy", DONE), ("Chemotherapy completed successfully", DONE),
    ("Dialysis was initially planned but later cancelled", ASK), ("Dialysis was postponed yesterday and completed today", DONE),
    ("Chemotherapy advised, IV fluids given", ASK), ("No dialysis required", ASK),
    ("Dialysis, not done", ASK), ("Chemotherapy cycle 3, deferred due to low counts", ASK), ("Patient did not undergo dialysis", ASK),
    ("Dialysis was not needed", ASK), ("Dialysis not necessary", ASK), ("Haemodialysis was not possible", ASK), ("Chemotherapy could not be given", ASK),
    ("Dialysis, performed on day 2", DONE), ("Haemodialysis done, no complications", DONE),
    ("Dialysis performed but patient refused second session", ASK),  # conservative: mixed wording goes to an officer
]


def day(text="", procedure=None, adm="2027-02-02", lines=(("Pharmacy", 5000),), diagnosis="Admitted for treatment"):
    return rules.adjudicate(claim(adm=adm, dis=adm, diagnosis=diagnosis, procedure=procedure, discharge_text=text, lines=lines), SMART)


@pytest.mark.parametrize("text,want", PHRASES)
def test_discharge_wording(text, want):
    r = day(text)
    assert (r["claim_type"], r["decision"], r["payable_amount"]) == ("daycare", want, 5000)


CATEGORIES = [("Phacoemulsification with IOL", "Cataract surgery not performed"), ("Haemodialysis done", "Haemodialysis cancelled"),
              ("Chemotherapy cycle 2 administered", "Chemotherapy withheld"), ("ESWL done for left renal stone", "ESWL deferred"),
              ("Tonsillectomy performed", "Tonsillectomy postponed"), ("Upper GI endoscopy done", "Endoscopy not done")]


@pytest.mark.parametrize("done,not_done", CATEGORIES)
def test_each_listed_procedure(done, not_done):
    assert day(done)["decision"] == DONE
    assert day(not_done)["decision"] == ASK


@pytest.mark.parametrize("done,not_done", CATEGORIES)
def test_procedure_field_against_discharge_text_goes_to_an_officer(done, not_done):
    r = day(not_done, procedure=done)
    assert r["decision"] == ASK and any("disagree" in q for q in r["queries"])


def test_bill_line_against_cancelled_text_goes_to_an_officer():
    r = day("Dialysis cancelled due to low BP", lines=(("Dialysis procedure charges", 4000), ("Pharmacy", 1000)))
    assert r["decision"] == ASK and any("disagree" in q for q in r["queries"])


def test_planned_then_done_elsewhere_is_done():
    assert day("Dialysis planned on admission", procedure="Haemodialysis")["decision"] == DONE


@pytest.mark.parametrize("text,want", [("Dialysis not done", ASK), ("History of dialysis", ASK), ("Dialysis performed", DONE), ("", ASK)])
def test_same_day_before_the_cut_off(text, want):
    r = day(text, adm="2026-12-31")
    assert (r["claim_type"], r["rules_version"], r["decision"]) == ("inpatient", "2026.1", want)
    assert not any(c.startswith("CR-") for c in r["clauses"])


@pytest.mark.parametrize("text,want", [("Dialysis not done", ASK), ("History of dialysis", ASK), ("Dialysis performed", DONE)])
def test_same_day_on_the_cut_off(text, want):
    r = day(text, adm="2027-01-01")
    assert (r["claim_type"], r["rules_version"], r["decision"]) == ("daycare", "2027.1", want)


def test_longer_stays_are_not_touched_by_the_day_care_check():
    for adm, dis in (("2026-11-01", "2026-11-04"), ("2027-02-01", "2027-02-04")):
        r = rules.adjudicate(claim(adm=adm, dis=dis, diagnosis="Pneumonia", discharge_text="History of dialysis. Dialysis not done", lines=(("Pharmacy", 5000),)), SMART)
        assert (r["claim_type"], r["decision"]) == ("inpatient", "approve")


def test_classification_does_not_depend_on_eligibility():
    assert day("Dialysis not done")["claim_type"] == "daycare"
    assert rules.adjudicate(claim(adm="2027-02-02", dis="2027-02-03", discharge_text="Day-care admission. Dialysis not done", lines=(("Pharmacy", 5000),)), SMART)["claim_type"] == "daycare"


@pytest.mark.parametrize("adm,kind", [("2026-12-31", "inpatient"), ("2027-01-01", "daycare")])
@pytest.mark.parametrize("procedure", ["Dialysis", "Endoscopy", "Chemotherapy", "Lithotripsy", "Tonsillectomy", "Cataract surgery"])
@pytest.mark.parametrize("phrase", ["{} was not done but medication given.", "{} was not completed.",
                                     "Not a candidate for {}.", "{} may be needed.", "History of {}.", "{} scheduled next week."])
def test_unconfirmed_procedure(adm, kind, procedure, phrase):
    for label in (None, procedure):
        result = day(phrase.format(procedure), procedure=label, adm=adm)
        assert (result["claim_type"], result["decision"]) == (kind, ASK)


def test_mention_alone_is_not_evidence():
    assert day("Discussion about dialysis")["decision"] == ASK
