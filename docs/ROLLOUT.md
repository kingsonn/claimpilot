# Rollout

The 5-officer pilot, success metrics and the 5 → 25 → region → all steps are in [DISCOVERY.md](DISCOVERY.md). This page covers how rule changes and releases reach a queue that is already running.

## Rule changes (how M7 went in)
- Each `Ruleset` has an `effective_from` date. The ruleset is picked by **admission date** only. Upload date, processing date and restarts do not change it, and tests pin this.
- A claim already in the queue gets the ruleset of its admission date whenever a worker picks it up. That is why M7 could ship mid-queue: a December admission read in January still gets the 2026 rules.
- Decided claims are never recomputed: field fixes, network changes and clearing a flag are refused once a claim is decided, and reprocess is only for claims that could not be read. Every change is audited with before and after values.
- Every result stores `rules_version` and `approve_share_pct`. The `adjudicated` and decision audit events store them too.
- Before release: `python evals/run_evals.py --check && python evals/gates.py`. The gate fails on any changed client-pack result or on a 2027 clause on a pre-2027 claim.

### What happens to work already in flight?

The admission date selects the financial rules. A pending job can pick up a newer procedure-evidence check or approval label threshold. Those versions are recorded on the result. For a release requiring identical evidence checks across a batch, pause intake and drain that batch first. Inspect the decision outbox and back up the database. Verify CR-08 and CR-09 on an isolated deployment before reopening intake. The [rollout examples](WALKTHROUGH.md) use those two claims to demonstrate the boundary.

## Release and rollback
1. CI green: unit tests, cached evals, gates, holdout, fraud cases, frontend build, Docker build.
2. Deploy the API and workers. Workers finish their current claim (lease 90 s) and new ones pick up the new code.
3. Watch `/api/health/ready` and the Performance screen for 1 hour: failures, `needs_check`, query rate.
4. **Rollback:** deploy the previous image. No migration is destructive. New fields (`approve_share_pct`, bill index `patient` and `total`, outbox `status_checks`) are optional, and old code ignores them.
5. **Kill switch for the copilot:** officers can decide claims without the suggestion. Turning the hook off (`EVAL_HOOK_ENABLED=false`) stops outside traffic.

## Human oversight that stays on
Every claim is signed by a person. The fast lane needs a tick per claim and holds back 1 in 20 for a full check. Fraud signals, an unknown network, an unconfirmed amount, a missing bill, discharge summary or ID, a hard-to-read page, uncertain day-care eligibility, and documents that disagree all keep a claim out of the fast lane.
