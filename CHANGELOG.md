# Changelog

## Hardening before the pilot: 26 December 2026
- **Invitation only.** A new account sees nothing until an admin allows its email. Closing access works on the next click. Existing accounts are unchanged.
- **Fast lane.** Claims with nothing unclear are listed together for sign-off, up to 20 at a time. A person still signs each one, and 1 clean claim in 20 is held back for a full check.
- **Reading.** Sideways and upside-down pages are turned. Bills with quantity and rate columns, page totals and pages out of order are read correctly. A page with no bill number joins the bill it completes.
- **Pages the wrong way up.** When the direction check is unsure, the page is read both ways and the readable one is kept.
- **Invented bills.** A bill that adds up but cannot be confirmed by the second reader goes to an officer.
- **Dates.** Dates such as 30/12/26 are turned into one form, and a two-digit year is no longer read as 1926. A date older than every rulebook goes to an officer. It used to stop the claim with an error.
- **Fewer false fraud alarms.** A discount, advance or tax row that explains a difference to the rupee is no longer called a wrong total. A discount or tax charge still goes to an officer, because the policy does not say how to treat it.
- **Duplicates.** A claim sent again keeps its first arrival time, so the original is not called a copy of its copy.
- **Sum insured is per policy year (clause 1.3).** Earlier payments made here in the same year now count.
- **Change request.** The claim type is in the decision reason for in-patient claims too, and day-care claims cite the 2027 rule. No amount changed.
- **Newer AI models.** Azure retires both models on 14 April 2027 and may upgrade them by itself. The service now adapts to the newer kind.
- Opening a claim is written to the audit trail.

## Pilot tools and AI safety: 25 December 2026
- Batch upload, letters in English and Hindi together, missing papers request, pilot scorecard.
- The policy number is read from the papers when nobody types it. Papers can be added later, and a claim sent back for papers opens again.
- Guardrails against trick text, checks on every AI answer, and a plain-code backup when the AI is down.
- Changed: a claim no longer fails when Azure is down. It reaches an officer marked as read by the backup.
- Changed: when the two readings of an amount disagree, the claim goes to an officer. No sample claim is affected.

## 2027.1 rules: shipped 25 December 2026, in force for admissions from 1 January 2027

Client change request M7, Starr Health's new policy year.

### What changed
1. **Day-care claims.** A claim is day-care when the discharge summary says "day care" or "day-care", or when admission and discharge are on the same date. Room-rent capping (4.1) and its proportionate deduction (4.2) are skipped. Non-payables (5.1), waiting periods (3.1, 3.2), the cataract limit (4.3) and co-pay (6.1) still apply. The type shows in the queue, on the claim and in the decision reason.
2. **Non-network co-pay.** 15% for a hospital outside the network, applied after every other deduction, added to the plan's own co-pay, and never above 30% in total.
3. **Hospital network list.** The workbench takes the network status from the hospital. If it is unknown the claim goes to the officer with a question, and the answer can be saved for that hospital.
4. **Test hook** result has `claim_type`. Nothing else in it changed.

### Why
Day-care treatment has no room stay, so a room limit made no sense for it. The co-pay steers members to network hospitals.

### How it was rolled out without touching claims in the queue
- Rules are a dated list (`RULESETS` in `backend/copilot/rules.py`). The **admission date** picks the version, not the date of processing. A claim admitted on 31 December 2026 gets 2026 rules even if it is read in March.
- The 2026 version was not edited. Running all 60 existing claims through both releases gives 60 identical results.
- Each result stores its `rules_version`. A decided claim is never worked out again.
- To undo it, remove one entry from the list. No data migration is needed either way.

### Tests
- Unit tests for the cut-off (31 December and 1 January, for both rules), the client's ₹50,000 example, every plan with and without network, the 30% cap, day-care wording, and the rules that must still apply.
- 16 new eval cases. Payable amount exactly right went from 38% with the old rules to 100% with the new ones.

### Reading of the request, to confirm with Starr Health
- Same-day stays for a treatment not on the client's day-care list are still day-care, as the request says, with a note to the officer.
- A same-day stay before 2027 stays "inpatient" under the old rules, with a note, because Annexure II was not in the policy pack.

## 2026.1 rules: first release, 25 December 2026
Ingestion, rules for the three plans, fraud signals, officer workbench, SOAP adapter, audit trail, evals.
