> Historical project record. For the current deployment, authentication and verification steps use the [evaluator guide](../docs/EVALUATOR.md).

# Starr Claims Copilot: PRD

## Problem
Starr Health gets 40,000 claims a month, 10 to 40 pages each, with a 4-day turnaround. The copilot reads the pages, applies the policy, flags fraud signals and hands a claims officer a sourced decision. Claim data must stay in India. Full brief items: M1 to M7 plus bonus.

## Users
- Claims officer: queue, review, override, letters, chat.
- Admin (`ADMIN_EMAIL`): also hospital network list, team, audit log.

## User choices
Own Azure deployments (South India), email and Google sign-in through managed Clerk, Hindi and mixed-language documents, fraud map, what-if, draft letters, on-premise install, officer chat.

## Implemented (25 December 2026)
- Async reading with retries and checkpoints, dated deterministic rules, clause quotes checked against the policy, four fraud signals.
- Workbench, overrides with audit, SOAP outbox with reconciliation.
- 1 January 2027 day-care and non-network rules, with changelog and 16 new eval cases.
- Test hook, evals, Docker Compose files, docs/REPORT.md, docs/DISCOVERY.md, docs/ARCHITECTURE.md.
- Second release, same day: batch upload, English and Hindi letters, missing papers request, pilot scorecard, guardrails (guard.py), backup without AI (fallback.py), safety evals.
- Tests: 66 unit tests, gold and change evals, safety evals (live) pass. Testing agent run 2 found no bugs; it skipped trick-bill, batch and late-papers flows, which were self-tested.

## Hardening (26 December 2026)
- Invite-only access, fast lane, sum insured per policy year, layout and direction fixes, date clean-up, officer hold for unconfirmed bills.
- 118 unit tests, live hook 12 of 12, fifth unseen layout set 8 of 8 on its only run.
- Open client question: "approve" is used when at least 95% is payable (gold set approvals include small deductions). The brief's wording says pay in full. An admin can now set this share to 100%.

## Third release (26 December 2026)
- Handwriting check (/handwriting): upload a real handwritten page and type what it says. It goes through the same straightening and reader as a claim. Each value is scored right, wrong or not read, with an optional character score for the whole page. Files are kept in GridFS, inside the insurer's database.
- Approval share (Team page, admin only): what share of the bill counts as Approve (50 to 100%, starts at 95%). A reason is required and every change is in the audit log. A change relabels only claims waiting for an officer, between Approve and Pay part; amounts never move. The rules engine, simulator and test hook all use the setting.
- Morning briefing (top of Queue): urgent claims (warnings, failed reads, past the 4-day limit), quick sign-offs with the total to pay, claims due within 24 hours, and the officer's own open claims.
- Fixed: the simulator crashed on claims stored before bill discounts were recorded.
- 122 unit tests pass; testing agent iteration 4 suite passes 17 of 17. Real handwriting is still unscored: only an AI-generated stand-in page was used.

## Hardening and evidence (27 December 2026)
- Day-care eligibility is now separate from classification: uncertain cases go to query. Duplicates need corroboration. Core reconciliation is stricter, with new outbox states processing and needs_check. `/api/health/ready` added. `PUBLIC_BASE_URL` and a hook fixture route added. After a diagnosis or procedure fix, the policy clauses are read again. The approval share is recorded on results and in the audit.
- Evidence: 278 tests; public hook with fresh reading 36/36 (gold 20, change 16); baseline gate 0/76 changed; holdout 44/44 first run; fraud cases 32/32; durability 600/600; testing agent iteration 5 with 0 critical issues.
- Docs added: EVALUATION, RULE_ASSUMPTIONS, SECURITY, RUNBOOK, ROLLOUT, TEST_MATRIX, WALKTHROUGH. Also a CI workflow, a Makefile and the frozen baseline in evals/baseline/d4d5d2e.
- Not verified: Docker build (no Docker in the sandbox), whether CI is active (needs a push), the hosting region, real handwritten Hindi.

## Second review fixes (28 December 2026)
- Day-care wording now separates performed, planned, cancelled, not done and history, and sends disagreeing papers to query (29/29 wording cases; 13/29 before). Reconciliation checks the decision. The evaluator has --strict and --sequential and validates the status URL. Health has can_process_new_claims and ?require_workers. /api/version and a hook timing route added.
- Final strict hook runs at app commit 1071aca: change 16/16 (concurrent and sequential), gold 20/20 (sequential). 417 tests. Deploy blocked: ECU balance 38, 50 needed.

## Not verified
- Docker Compose install has not been run.
- Real Google sign-in by the named admin, load at 40,000 a month, real Hindi handwriting, hosting region of the demo.

## Backlog
- P0: publish, public GitHub repository, admin's first sign-in.
- P1: run the Docker install, load test, real network list and Annexure II.
- P2: Starr's own sign-in, daily off-site audit copy, scanned handwriting set.

## Design decision
Uploaded files are kept in MongoDB, not Emergent Object Storage, so the on-premise install keeps all documents inside the insurer's network.
