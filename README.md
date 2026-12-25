# Starr Claims Copilot

Reads a health insurance claim file, works out what the policy pays, points out what looks wrong, and leaves the decision to a claims officer.

**Start with [docs/REPORT.md](docs/REPORT.md)**: the whole project in simple words, with every question we expect to be asked.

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
- AI cost is ₹1.62 a claim at assumed list prices and ₹90 to the dollar (`backend/copilot/ai.py`). Four claims sent through the live test hook took 12 to 24 seconds each.

**Safety:** `python evals/run_safety.py` tests tricks on the page, the AI being down and made-up amounts. Add `--live` to send them to the real models. The last run is on the Test results screen.

## Run it

**On your own servers** (Docker Compose: web, API, 2 workers, MongoDB):
```bash
cp deploy/env.example .env      # fill in the Azure, core system and sign-in keys
docker compose up -d --build    # http://localhost:8080
docker compose exec api python -m copilot.seed    # optional: load the sample claims
```
**Tests:** `pip install -r deploy/requirements.txt pytest && pytest`

**Read the documents again with Azure:** delete `evals/cache/pack` and `evals/cache/change`, then `python evals/extract_pack.py`.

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
  assist.py     officer chat and letters
frontend/       officer workbench (React)
evals/          test runner, cases, saved readings       tests/   66 unit tests
```
