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
- Tests: 44 unit tests pass. Testing agent run 1 found 3 UI issues; all were fixed and self-tested. No second agent run.

## Not verified
- Docker Compose install has not been run.
- Real Google sign-in by the named admin, load at 40,000 a month, real Hindi handwriting, hosting region of the demo.

## Backlog
- P0: publish, public GitHub repository, admin's first sign-in.
- P1: run the Docker install, load test, real network list and Annexure II.
- P2: Starr's own sign-in, daily off-site audit copy, scanned handwriting set.

## Design decision
Uploaded files are kept in MongoDB, not Emergent Object Storage, so the on-premise install keeps all documents inside the insurer's network.
