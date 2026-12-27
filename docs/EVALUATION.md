# Evaluation

All numbers below were measured on 27 December 2026 on the working tree on top of commit `d4d5d2e`. The baseline is the same suites run on `d4d5d2e` before any change, stored in `evals/baseline/d4d5d2e/`. It is never overwritten.

## Modes
| Mode | What runs | Command | AI cost |
|---|---|---|---|
| A Unit | rules, M7 boundaries, co-pay table, invariants, fraud, SOAP (mocked), hook HTTP contract | `pytest -q` | none |
| B Cached regression | saved page readings → today's merge, fraud and rules code | `python evals/run_evals.py --check && python evals/gates.py && python evals/replay_blind.py` | none |
| C Fresh documents | original PDFs and photos read again by Azure, then the whole pipeline | covered by D: every hook run reads the pages afresh | Azure |
| D Deployed hook | only `POST /api/eval/claims` and the status URL | `python evals/e2e_hook.py --base URL --set gold\|change` | Azure |
| E Robustness | bad photos, worker crash, trick text | `evals/stress.py`, `evals/durability.py`, `evals/run_safety.py` | stress and safety use Azure |
| F Holdout | 44 claims at the facts level with hand-worked answers; 32 labelled fraud and look-alike cases | `python evals/holdout_rules.py`, `python evals/fraud_cases.py` | none |

## Results
| Suite | n | Payable exact | Decision | Claim type | Fields | Fraud P / R | Wrong payment suggested |
|---|---|---|---|---|---|---|---|
| B gold 20, baseline | 20 | 100% | 100% | 100% | F1 1.0 | 1.0 / 1.0 | 0 |
| B gold 20, now | 20 | 100% | 100% | 100% | F1 1.0 | 1.0 / 1.0 | 0 |
| B change requests, 2026 rules → 2027 rules | 16 | 38% → 100% | 75% → 100% | 44% → 100% | 1.0 | 1.0 / 1.0 | 0 |
| B client pack 60 + change 16, compared with baseline | 76 | 0 changed results | | | | | |
| B five blind layout sets, cached replay (baseline = now) | 44 | 100% | 100% | 100% | F1 1.0 | 1.0 / 1.0 | 0 |
| **D public hook, gold, fresh Azure reading** | 20 | **100%** | **100%** | **100%** | 100% (100 of 100) | 1.0 / 1.0 | 0 |
| **D public hook, change requests, fresh reading** | 16 | **100%** | **100%** | **100%** | 100% (80 of 80) | 1.0 / 1.0 | 0 |
| F rules holdout, first run | 44 | 100% | 100% | 100% | n/a | n/a | 0 |
| F fraud cases, first run | 32 (20 planted, 12 look-alikes) | n/a | n/a | n/a | n/a | 1.0 / 1.0, 0 false positives | n/a |
| E durability: 600 claims, a worker killed at 301 | 600 | 600 right | | | | | finished twice: 0 |

Reports are in `evals/reports/`. Hook runs (D): `e2e_hook_gold*.json` and `e2e_hook_change*.json`. Holdout, fraud and approval threshold: `holdout_rules.json`, `fraud_cases.json`, `approval_threshold.json`. Cost and timing: `e2e_hook_cost_timing.json`. Chat: `chat_checks.json`.

**Latency and cost (D, measured on the preview, 36 claims, about 3.9 pages each):**
- Processing time, median: 18.6 s, of which 17.1 s is reading pages.
- From submission to ready: p50 119 s and p95 205 s for the gold run, because 20 claims arrived at once and the preview runs 3 worker slots. The change run (16 claims) was p50 51 s.
- AI cost: ₹1.46 per claim on average, ₹3.16 at most. This is **estimated** from token counts at list prices (`ai.PRICES`), not taken from the Azure bill.
- Retries: 0.

## What these numbers do not show
- Gold, change and blind sets were all used while building, so mode B shows the code has not regressed. It does not show how unseen claims go.
- First runs on new layouts are the honest guide: see `evals/cache/*first_run.txt` and the README table.
- We wrote the holdout (F) and its expected rupees by hand from the policy text, without running the engine, and saved the first run (`holdout_first_run.json`). But the same team wrote the engine, so it is a check on reading the rules, not an independent audit. It works on facts, not documents.
- Fraud cases are made from page records, not drawn documents. Real duplicates across months of claims have not been seen.
- No genuine handwritten Hindi has been scored. The Handwriting check screen is ready for real papers.
- Latency is measured on a small preview box. Production capacity in `docs/RUNBOOK.md` is a projection.

## Gates (fail CI)
`run_evals.py --check` fails on any gold or change case. `gates.py` fails on any changed client-pack or change result against the baseline manifest, or on a 2027 clause on a pre-2027 claim. `holdout_rules.py --check` and `fraud_cases.py --check` fail on any miss. `pytest` includes the hook schema and the financial invariants.
