# Starr Claims Copilot

Reads a health insurance claim file, works out what the policy pays, points out what looks wrong, and leaves the decision to a claims officer.

[Open the Azure pilot](https://claimpilot-starr-in.centralindia.cloudapp.azure.com) · [Evaluator guide](docs/EVALUATOR.md) · [Walkthrough](docs/WALKTHROUGH.md) · [Measured results](docs/EVALUATION.md) · [Architecture](ARCHITECTURE.md) · [AI usage log](AI_USAGE.md)

**Try the change request first.** Compare CR-08 and CR-09 across midnight on the policy cutoff, then open CR-04. A ₹50,000 eligible bill receives 20% age co-pay plus 15% outside-network co-pay. The 30% combined cap leaves ₹35,000 payable. The officer can trace the deductions to individual lines and policy clauses.

| Evidence | Observed result |
|---|---|
| Public HTTPS evaluation with real inference | 20/20 gold and 16/16 M7 fully correct, ₹0 mean absolute payable error |
| Sequential 10 / 20 / 40 page cases | 30.5 / 51.7 / 106.5 seconds, timing only |
| Rule change safety | 76 historical outputs checked, no unexplained changes or early M7 clauses |
| Recovery | 76 claims, 334 pages, 668 stored files and 152 audit entries matched after restore |

The scores measure known synthetic cases. [First attempts and remaining gaps](docs/EVALUATION.md) show where the system struggled.

## Test logins

| Reviewer | Access | How to start |
|---|---|---|
| Automated evaluator | No account, cookie or API key | Send synthetic documents to `POST /api/eval/claims`, then GET the returned `status_url`. [Request and response](docs/EVALUATOR.md) |
| Manual evaluator | Claims officer · `test@gmail.com` | [Sign in](https://claimpilot-starr-in.centralindia.cloudapp.azure.com/sign-in) with the id: "test@gmail.com" & password "qwertyuiopasdfghjkl". Open the queue and search for CR-04. |
| Administrator | Private operator access only | On a fresh installation, use the interactive bootstrap in [Setup](#run-it). |

Verified in a fresh Chrome session on 27 December 2026. The officer could open the queue, could not access the admin user list, and lost access on logout. This is a shared synthetic pilot. Inspect records without submitting decisions or changing evidence. Test writes on a separate installation. No password belongs in this repository.

## Feature status

| Area | Status | Evidence or limit |
|---|---|---|
| M1 · discovery and rollout | Documented | [Five-officer plan](docs/DISCOVERY.md) and [data model and trade-offs](ARCHITECTURE.md). Full-volume capacity remains projected. |
| M2 · ingestion | Live | Queued multi-file extraction with retries and page checkpoints. Two fresh document layouts passed. |
| M3 · adjudication | Live | Deterministic line calculations with checked policy citations. [Approval threshold rationale](docs/RULE_ASSUMPTIONS.md) |
| M4 · fraud | Live | All four public signals. Sequential duplicate pair and 32 structured checks passed. |
| M5 · workbench | Live | Officer queue, evidence and overrides. Login and role boundaries tested in Chrome. |
| M6 · core | Sandbox verified | SOAP sessions, retries, outbox and reconciliation. No production insurer connection. |
| M7 · 2027 rules | Live | 16/16 cases passed. Admission date selects the policy version. [Changelog](CHANGELOG.md) |
| Additional features | Available | Audit chain, claim chat, Hindi letters, handwriting scoring and Docker Compose. Genuine pen-written Hindi accuracy remains unmeasured. |

## AI usage log

[Development and runtime AI log](AI_USAGE.md) records what AI helped build, which models read claims, what stays deterministic, how outputs were verified and how inference cost was estimated. [Per-case timing and usage](docs/EVALUATION.md) are available for the public evaluation.

## Architecture at a glance

```
 files (upload, batch folder, hook links)
        │
  FastAPI ──► MongoDB queue (lease, retries, page checkpoints) ──► workers
        │                                                         │  straighten page, local OCR positions
        │                                                         │  Azure OpenAI (South India) fills a fixed form per page
        │                                                         ▼
        │                       merge pages ─► second reading check ─► rules.py (dated, deterministic, Decimal)
        │                                                         ├─► fraud.py (4 client flags + advice)
        ▼                                                         ▼
  React workbench: source highlight, breakdown, chat, fast lane, override ─► outbox ─► SOAP core (session, RequestId, reconcile)
```

**Latest evidence (27 Dec 2026, [docs/EVALUATION.md](docs/EVALUATION.md)):** through the public test hook with every page read again by Azure, **36 of 36** claims fully right (gold 20 and change requests 16): payable, decision, claim type and fraud flags, with 0 schema violations. Against the frozen baseline, 0 of 76 historical results changed. Hand-worked rules holdout: 44 of 44 on its first run. Labelled fraud and look-alike cases: 32 of 32, with 0 false positives.

Demo script: [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md).

| Read | For |
|---|---|
| [docs/DISCOVERY.md](docs/DISCOVERY.md) | Problem, 5-officer pilot, success metrics, risks, data residency, rollout |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the parts fit, what happens when one fails, scaling to 40,000 claims a month |
| [CHANGELOG.md](CHANGELOG.md) | The Starr Health change request (M7) and how it was rolled out |

## Results

Run `python evals/run_evals.py`. It takes seconds and costs nothing, because the page readings are saved in `evals/cache`.

| | Client's 20 gold claims, before | after | 16 new change-request cases, before | after |
|---|---|---|---|---|
| Payable amount exactly right | 100% | **100%** | 38% | **100%** |
| Average amount error | ₹0 | **₹0** | ₹3,548 | **₹0** |
| Decision right | 100% | **100%** | 75% | **100%** |
| Claim type right | 100% | **100%** | 44% | **100%** |
| Field F1 (name, dates, diagnosis, total) | 1.0 | **1.0** | 1.0 | **1.0** |
| Fraud precision / recall | 1.0 / 1.0 | **1.0 / 1.0** | 1.0 / 1.0 | **1.0 / 1.0** |

"Before" is the 2026 rules, "after" is the release with the 1 January 2027 change. All 60 claims in the client's pack give an identical result before and after. Cited clauses match the gold set on 20 of 20.

Read these numbers with care:
- The gold set was used while building, so 100% there shows the rules are right, not how the system does on unseen claims. The hidden claims are the fair test.
- We wrote the 16 new cases ourselves (5 day-care, 3 non-network, 3 both, 3 cut-off, 2 Hindi). Expected amounts were worked out by hand in `evals/case_specs.json`.
- Fraud numbers rest on few planted cases: 2 in the gold set, 2 in ours.
- The cached cost estimate was ₹1.62 per claim. The independent Azure run estimated ₹72.465 across 39 cases including large files. Both are model-based estimates.

### Claims it was not built on

The table above is the easy test. These are harder, use the live models, and found real faults.

| Test | First run | After fixing |
|---|---|---|
| **Bad photos:** the 20 gold claims tilted, blurred, shadowed, shrunk, some sideways or upside down (`evals/stress.py`) | amounts 100%, decisions 90%, fraud precision 0.40 | 100%, 100%, 1.0 |
| **New bill layouts:** 12 claims with quantity and rate columns, two-page bills out of order, discounts, GST columns (`evals/blind.py`) | amounts 100%, decisions 42%, fraud precision 0.67 | 100%, 100%, 1.0 |
| **Second layout set:** 8 claims (`--second`) | amounts 100%, honest claims still sent for needless checks | 100%, 100%, 1.0 |
| **Third layout set:** 8 claims (`--third`) | amounts 75%, decisions 75%, fraud precision 0.50 | 100%, 100%, 1.0 |
| **Fourth layout set:** 8 claims (`--fourth`) | crashed on a misread year | 100%, 100%, 1.0 |
| **Fifth layout set:** 8 claims, run once, nothing changed after it (`--fifth`) | **amounts 100%, decisions 100%, fraud precision 1.0** | not needed |
| **Crash:** 600 claims, 2 workers, one killed halfway (`evals/durability.py`) | 600 finished, none twice, all amounts right | |

- No wrong amount got past an officer in a first run that finished. While fixing the third set, one did: a page turned upside down was read as an invented bill that added up. A bill the second reader cannot confirm at all now always goes to an officer.
- After a fix, a test is no longer blind. The first-run column is the honest guide to brand-new layouts, and the fifth set is the latest one. We drew all five ourselves and they share one page generator, so real hospital bills will vary more.
- Small sets: 64 claims in all. Handwriting is a computer font, not a real pen.
- GPT-6 Luna scored the same as our models on the bad photo test. It is not offered with processing kept in India, so it was tried on made-up claims only.

**Safety:** `python evals/run_safety.py` tests tricks on the page, the AI being down and made-up amounts. Add `--live` to send them to the real models. The last run is on the Test results screen.

## Run it

### Setup and .env.example

Use a clean checkout. Copy [`.env.example`](.env.example) to `.env` once in the repository root (the [Compose template](deploy/env.example) has the same values), then set ADMIN_EMAIL, Azure inference settings and the sandbox SOAP settings. Never put provisioning credentials in this file. With a filled runtime file, run from the repository root.

~~~sh
docker compose -p claimpilot27 up -d --build
docker compose -p claimpilot27 exec api python -m copilot.access
docker compose -p claimpilot27 exec api python -m copilot.seed
~~~

Open http://localhost:8080. The second command privately asks twice for a 14–256 character administrator password. It refuses a populated account database. Use Team to create accounts, reset passwords and disable access. No public registration. Passwords use Argon2id. MongoDB stores session digests with a sliding one-hour idle deadline and a 12-hour absolute limit. State changes require the same-origin client header. Serve the frontend and API on the same origin. Set COOKIE_SECURE=true for HTTPS.

The seed imports 60 client files and 16 M7 cases into demo-pack and demo-change. It skips existing imports. It uses cached readings and runs policy retrieval, verification, interpretation and adjudication through workers. Some Azure calls still occur. Historical reading costs are included in the displayed estimate. Use python -m copilot.seed --fresh in a separate empty installation for live ingestion. Never use expected answers as inputs. Demo, desk and hook records have separate duplicate and balance scopes.

For an isolated regression run copy the runtime settings into another clean checkout with a distinct Compose project, DB_NAME and host port. Enable EVAL_HOOK_ENABLED and set PUBLIC_BASE_URL to that installation. POST /api/eval/claims returns a status_url. Poll it until ready or failed. Use public synthetic links, including --files-base when testing on localhost. The downloader blocks private network destinations. Keep sequential duplicates in the same database. See [evaluation details](docs/EVALUATION.md).

### Run tests outside Compose

Use Python 3.11 and Docker. The host test process needs its own MongoDB connection. Compose normally supplies that connection inside the container network. Run the following in a POSIX shell using a disposable test database.

~~~sh
docker run -d --rm --name claimpilot-test-mongo -p 127.0.0.1:27197:27017 mongo:7
export MONGO_URL=mongodb://127.0.0.1:27197 DB_NAME=ci WORKER_CONCURRENCY=1 PYTHONUTF8=1
python -m pip install -r deploy/requirements.txt pytest
python -m pytest -q
python evals/run_evals.py --check
python evals/gates.py
python evals/replay_blind.py
python evals/holdout_rules.py --check
python evals/fraud_cases.py --check
docker stop claimpilot-test-mongo
~~~

For the optional paid HTTP evaluation, use a separate test deployment.

~~~sh
python evals/e2e_hook.py --base https://YOUR-ISOLATED-HOST --set gold --sequential --strict
~~~

The final local run passed **523 Python tests** with MongoDB. The earlier baseline passed 417. CI runs backend tests, cached gates, a frozen Yarn frontend build and a Docker startup check. The separate Chrome role test runs locally. [Public and offline measurements](docs/EVALUATION.md) include timing, inference costs and limitations. See the [runbook](docs/RUNBOOK.md), [residency boundaries](docs/SECURITY.md) and [rollout plan](docs/ROLLOUT.md).

For fresh Azure inference, keep the tracked cache intact and use the [isolated HTTP procedure](docs/EVALUATOR.md).

## Test hook

On when `EVAL_HOOK_ENABLED=true`. `POST /api/eval/claims` and `GET` on the returned `status_url`, exactly as in the brief, plus `"claim_type": "inpatient" | "daycare"` in the result.

## Where things are

```
backend/copilot/
  rules.py      all money decisions, versioned by date. No AI, no database
  extract.py    AI reads one page into a strict form
  pages.py      opens files, straightens pages, second reading by position
  assemble.py   merges pages into one claim, keeps the source of each value
  clauses.py    AI reads policy wording; quotes are checked against the policy
  fraud.py      fraud and quality signals
  pipeline.py   queue, retries, checkpoints, outbox to the core
  soap_core.py  SOAP adapter
  hook.py       test hook          api.py / access.py   officer API and roles
  guard.py      protection against trick text and made-up answers
  fallback.py   plain-code reader and answers for when the AI is down
  papers.py     missing papers and the request letter
  hindi.py      fixed Hindi wording        scorecard.py  pilot scorecard
  fastlane.py   which claims are clean enough for quick sign-off
  assist.py     officer chat and letters
frontend/       officer workbench (React)
evals/          test runner, cases, saved readings, reports/, baseline/      tests/   417 tests
```
