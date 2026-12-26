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
- Open client question: "approve" is used when at least 95% is payable (gold set approvals include small deductions). The brief's wording says pay in full.

## Not verified
- Docker Compose install has not been run.
- Real Google sign-in by the named admin, load at 40,000 a month, real Hindi handwriting, hosting region of the demo.

## Backlog
- P0: publish, public GitHub repository, admin's first sign-in.
- P1: run the Docker install, load test, real network list and Annexure II.
- P2: Starr's own sign-in, daily off-site audit copy, scanned handwriting set.

## Design decision
Uploaded files are kept in MongoDB, not Emergent Object Storage, so the on-premise install keeps all documents inside the insurer's network.
