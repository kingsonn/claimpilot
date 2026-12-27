"""Core reconciliation for every submitted decision against every terminal status the core could state."""
import pytest

from copilot import pipeline

DECISIONS = ["approve", "partial", "reject", "query"]
STATED = {"APPROVED": {"approve"}, "PARTIAL": {"partial"}, "REJECTED": {"reject"}, "DENIED": {"reject"}, "QUERY": {"query"},
          "ON_HOLD": {"query"}, "PAID": {"approve", "partial"}, "SETTLED": {"approve", "partial"}}


def live(status, reference="ABC", amount=50000.0):
    return {"status": status, "reference": reference, "payable_amount": amount}


@pytest.mark.parametrize("decision", DECISIONS)
@pytest.mark.parametrize("status", sorted(STATED))
def test_status_that_states_a_decision(decision, status):
    item = {"reference": "ABC", "amount": 50000, "decision": decision}
    state, why = pipeline.reconcile(item, live(status))
    assert state == ("reconciled" if decision in STATED[status] else "mismatch")
    if state == "mismatch":
        assert "contradicts" in why


def test_approve_against_rejected_is_never_reconciled():
    assert pipeline.reconcile({"reference": "ABC", "amount": 50000, "decision": "approve"}, live("REJECTED"))[0] == "mismatch"


@pytest.mark.parametrize("decision", DECISIONS)
@pytest.mark.parametrize("status", ["DECIDED", "decided", "CLOSED", "COMPLETED"])
def test_generic_finished_status_matches_any_decision(decision, status):
    assert pipeline.reconcile({"reference": "ABC", "amount": 50000, "decision": decision}, live(status))[0] == "reconciled"


@pytest.mark.parametrize("status", ["RECEIVED", "PENDING", "PROCESSING", "IN_PROGRESS"])
def test_still_working(status):
    assert pipeline.reconcile({"reference": "ABC", "amount": 50000, "decision": "approve"}, live(status))[0] == "sent"


@pytest.mark.parametrize("status", ["VOIDED", "", None, "SOMETHING_NEW"])
def test_unknown_status_needs_a_person(status):
    assert pipeline.reconcile({"reference": "ABC", "amount": 50000, "decision": "approve"}, live(status))[0] == "needs_check"


def test_reference_and_amount_checked_before_status():
    item = {"reference": "ABC", "amount": 50000, "decision": "approve"}
    assert pipeline.reconcile(item, live("APPROVED", reference="XYZ"))[0] == "mismatch"
    assert pipeline.reconcile(item, live("APPROVED", amount=49000.0))[0] == "mismatch"
    assert pipeline.reconcile(item, live("APPROVED", amount=None))[0] == "mismatch"
    assert pipeline.reconcile(item, live("APPROVED", amount=50000.4))[0] == "reconciled"
