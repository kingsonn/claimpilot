# Changelog

## 27 December 2026 — Evaluator readiness

- Added UTF-8 manifest loading and regression tests for all eight HTTP datasets after reproducing a Windows decoding failure. Invalid replies now fail strict evaluation without losing the rest of a batch.
- Added explicit false approval, field micro F1 and measured cost reporting. Rescoring the three saved Azure runs preserved their existing aggregate values.
- Added an anonymous public preflight, disposable Chrome role checks and two synthetic PDF layouts. [Results and limitations](docs/EVALUATION.md) distinguish fresh inference from cached tests.
- Updated the [review guide](docs/EVALUATOR.md), residency, backup, capacity and rollout notes. No runtime, policy version, decision threshold or hook response changes.


## 27 December 2026 — Independent pilot branch
- Replaced hosted identity and preview scripts with local accounts, Argon2id, expiring MongoDB sessions and an interactive first-admin CLI.
- Separated demo, upload and hook histories and isolated runtime settings. Added fresh seed mode and pilot deployment helpers.
- Revised day-care evidence checks while keeping admission-date rules and approval share. Preserved the prior review entry and its original date below.
- Corrected Hindi comparison and the historical timing-only aggregate from its original rows. No historic measurements were rerun to obtain that correction.

## Second review fixes: 28 December 2026
- **Day-care procedure wording.** "Not done", "not performed", "cancelled", "not administered", "ruled out", "refused" and "history of" no longer count as the procedure being done. "No complications after dialysis" and "No bleeding following endoscopy" now do. If one paper shows the procedure done and another says it was not, the claim goes to an officer. 29 of 29 wording cases right, up from 13 of 29 (both counted with the same 29 cases). The check carries its own version, `eligibility_checks`, separate from the dated financial rulesets ([RULE_ASSUMPTIONS.md](docs/RULE_ASSUMPTIONS.md) A3).
- **Core reconciliation checks the decision.** A core status that states a decision (APPROVED, PARTIAL, REJECTED, QUERY, PAID and so on) must agree with what we sent, or the claim is shown as a mismatch. The sandbox's generic DECIDED still reconciles. RequestIds, retries and the outbox are unchanged.
- **Evaluator.** `e2e_hook.py --strict` exits 1 on any failed, unfinished, wrongly shaped or wrong answer, or on a bad status URL (parsed, same host, https behind https, never local unless `--allow-local`). "Fully right" now needs every field too. `--sequential` measures latency without queueing, and stage times come from `GET /api/eval/claims/{id}/timing`. The status contract is unchanged.
- **Health and version.** `can_process_new_claims` and `?require_workers=true` on `/api/health/ready`. `/api/version` shows the build commit. Docker CI asserts `workers_alive >= 1` and the commit.
- **Timing.** Downloads and the policy fetch are timed per claim (`download_parallel`, `policy_fetch_parallel`).
- Tests: 417. That is 139 new: day-care wording 52, reconciliation 58, evaluator 29.

## Hardening and evidence: 27 December 2026
Compatibility: no historical result changed. `evals/gates.py` compared the 60 pack claims and 16 change cases with the frozen baseline `d4d5d2e`: 0 changes. The hook schema is unchanged. New database fields are optional.
- **Day-care eligibility is separate from classification.** M7 classification is unchanged. A day-care or same-day claim must show a listed procedure as *done*: the procedure field, the discharge summary or a bill line. A diagnosis alone, or "advised", "planned" or "not done", does not count. Otherwise the claim goes to `query` and is never rejected. Before, it only added a note and could recommend payment. Same-day stays before 2027 follow clause 1.1 the same way.
- **Duplicate bills need corroboration.** The same invoice number at another hospital, or an identical package bill for another patient, is now advice, not the `duplicate_bill` flag. Real copies, renumbered copies and older index rows are still caught. The flag shows what matched.
- **Core reconciliation is stricter.** "Confirmed by core" now needs a finished core status, our reference and our amount. Other states are named: still processing, needs a check by hand (unknown status, or stuck after 10 checks), mismatch with the reason. The RequestId stays the same on every retry.
- **Approval share recorded.** Each result and decision audit stores the share in force. Gold-label analysis: `evals/approval_threshold.py`, [RULE_ASSUMPTIONS.md](docs/RULE_ASSUMPTIONS.md). The default stays 95%.
- **Officer fixes to diagnosis or procedure** read the policy clauses again instead of reusing the old reading. The audit stores the decision and claim type before and after.
- **Hook:** `PUBLIC_BASE_URL` override for the status URL, and a synthetic fixture route while the hook is on, so `evals/e2e_hook.py` can test end to end.
- **Health:** `/api/health/ready` shows the queue, workers alive, the outbox, the AI breaker and core retries. It returns 503 when claims are waiting with no worker.
- **Chat** also sees the co-pay, the clauses, the approval share and where each field came from (printed or inferred, page, documents agreeing).
- **Engineering:** CI workflow, Makefile, frontend lockfile copy for Docker, baseline manifest, 156 new tests, holdout of 44 hand-worked claims, 32 fraud cases, a public-hook evaluator, a blind replay, and new docs (EVALUATION, RULE_ASSUMPTIONS, SECURITY, RUNBOOK, ROLLOUT, TEST_MATRIX, WALKTHROUGH).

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
