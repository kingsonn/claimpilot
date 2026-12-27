# Evaluation

## Public Azure verification on 27 December 2026

[Deployed source and synthetic datasets](https://github.com/kingsonn/claimpilot/tree/2a29347cfed5192c087289d3f358bbc393f50ff2) · [Public pilot](https://claimpilot-starr-in.centralindia.cloudapp.azure.com). The tests used real Azure inference and the public HTTPS hook on a D2s v4 VM, with a separate database and two job slots inside the verification API. The pilot uses two dedicated worker containers. The demo import overlapped the concurrent tests. These timings include polling and queue delays and do not predict sustained production throughput.

| Public run | Completed | Exact cases | Schema valid | Ack median (s) | Completion p50 / p95 / max (s) | Queue median (s) | Estimated AI INR |
|---|---|---|---|---|---|---|---|
| [M7](../evals/reports/e2e_hook_change_concurrent_pilot27.json) | 16/16 | 16 | 16 | 0.06 | 198.7 / 364.3 / 385.6 | 155.145 | 11.635 |
| [Gold](../evals/reports/e2e_hook_gold_concurrent_pilot27.json) | 20/20 | 20 | 20 | 0.07 | 261.2 / 400.3 / 400.4 | 228.65 | 38.182 |
| [Sequential timing](../evals/reports/e2e_hook_latency_sequential_pilot27.json) | 3/3 | unscored | 3 | 0.04 | 51.7 / 106.5 / 106.5 | 0 | 22.648 |

Zero failures or timeouts. Both scored sets reached 100% exact payable, decision and type accuracy, ₹0 MAE and fraud precision and recall of 1.0. All 180 required fields matched, giving micro F1 of 1.0 under one prediction per field. No false approvals among 27 expected non-approvals. Query rates were 12.5% M7 and 10% gold. The 10, 20 and 40 page documents took 30.5, 51.7 and 106.5 seconds. Median page reading took 44.334 s on M7 and 32.4665 s on gold. Linked reports include per-stage times. Total estimated inference was ₹72.465 for these 39 runs. Known synthetic cases cannot establish unseen accuracy.

Before these batches, CR-02 followed by CR-15 correctly detected a duplicate across a verification container restart. A separate workbench upload returned ₹35,000 with network off and ₹40,000 with network on. The audit chain, protected image, clause texts, login, logout, chat response and rejection of an override without a reason were checked through the API. Automated cases never entered the persistent pilot’s duplicate history.

## Follow-up checks on 27 December 2026

The public service answered the anonymous preflight with two workers ready and an empty queue. To preserve evaluator history we started a second API on loopback inside a disposable container using the same Azure image, new MongoDB database and regional inference. It downloaded files over public HTTPS. We validated the returned public status URL, then polled its path through that isolated API. This rerun checked inference and state transitions separately from the public ingress test above.

| Serial case | What it checks | Seconds to ready | Estimated INR |
|---|---|---:|---:|
| CR-02 | First bill | 18.1 | 0.676 |
| CR-15 | Duplicate of CR-02 | 16.1 | 0.676 |
| CR-04 | Non-network Senior cap | 14.1 | 0.600 |
| CR-08 | Before cutoff | 12.1 | 0.600 |
| CR-09 | At cutoff | 12.1 | 0.601 |

All five matched schema, all fields, rupees, decision, claim type and fraud flags. A second poll reproduced each result. A separate [layout probe](../evals/layout_probe.py) rendered two fresh PDFs from **known facts** and fed them directly into the deployed worker. The portrait inpatient file paid ₹35,000 in 12 seconds. The landscape day-care file placed the bill first and paid ₹32,200 in 10 seconds. Both matched every scored component. Estimated inference was ₹0.482 and ₹0.494 respectively. These cases test layout variation. They do not test unseen medical facts, handwriting or queue capacity.

To reproduce the paid layout probe from a clean Compose checkout on Linux, configure inference and SOAP, start MongoDB, and use a new database name per run. Only the synthetic data and evaluator directories are mounted for the test.

~~~sh
docker compose run --rm -T --no-deps -v "$PWD/evals:/checks/evals:ro" -v "$PWD/data:/checks/data:ro" -e DB_NAME=layout_probe_$(date +%s) api python - < evals/layout_probe.py
~~~

The separate local headless Chrome test passed both roles on disposable Compose services. It covered sign-in, refresh, the empty queue, Team restrictions, What-if, Handwriting and logout. Populated claim review and image access were verified by API. No genuine handwritten sample was supplied.

## Independent local run on 27 December 2026

The original ce12999 baseline passed 417 CI tests. The first independent release passed 504 tests with MongoDB. After adding evaluator regressions and dataset checks, the local suite passed 523 with one Starlette test-client deprecation warning. The cached gold and change set each had exact payable, decision and type accuracy of 100%, MAE ₹0, field F1 1.0. The 76-case gate reported zero unexplained changes and no early M7 clauses. The structured holdout passed 44/44. Fraud passed 32/32 with precision and recall 1.0.

The following measurements used real Azure inference through localhost nginx and Docker workers. Public synthetic input URLs were pinned to ce12999. They used an unlabelled development image before the final hook status isolation and queue reporting fixes. The demo import and local tests overlapped the concurrent runs. Do not use these times as single-claim or public service benchmarks.

| Local run | Completed / submitted | Fully right | Schema valid | p50 / p95 / max seconds | Median wait seconds | Estimated AI INR |
|---|---|---|---|---|---|---|
| [Gold concurrent](../evals/reports/e2e_hook_gold_concurrent_local27.json) | 20/20 | 20 | 20 | 126.8 / 231.2 / 237.2 | 82.155 | 35.848 |
| [M7 concurrent](../evals/reports/e2e_hook_change_concurrent_local27.json) | 16/16 | 16 | 16 | 117.05 / 199.8 / 208.8 | 64.08 | 11.632 |
| [10, 20, 40 pages sequential](../evals/reports/e2e_hook_latency_sequential_local27.json) | 3/3 | unscored | 3 | 42.1 / 108.3 / 108.3 | 0.38 | 24.822 |

Both scored runs had ₹0 MAE, every expected field correct, fraud precision and recall 1.0, no wrong payments, and no failures. Query rates were 10% and 12.5% respectively. The large files took 35.1, 42.1 and 108.3 seconds. Queue medians were recomputed from saved lease start and receipt timestamps after a duration subtraction produced a negative value. Retries include the time up to the latest lease. Per-stage timings are in the linked JSON. The separate historical latency report now counts 3 completions, zero scores and a 27.9 s median using the original rows.

On a separate local database CR-02 completed in 16.1 seconds. After restarting the API and worker process, the same login and status still worked and CR-15 completed in 14.1 seconds with duplicate_bill. A three-file CR-04 upload returned ₹35,000, with an intact audit chain and a protected source image. Changing network to true yielded ₹40,000. An override without a reason returned 422. The SOAP sandbox independently recorded and reconciled one synthetic zero-payment query. No demo decision was submitted.

## Historical evidence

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

## Historical preview on 27 December 2026 at 1071aca
This earlier preview used the public hook in strict mode with fresh Azure readings. For the current independent deployment use the Azure results at the top of this page.

| Set | Mode | Claims | Fully right (schema, payable, decision, type, flags, all 5 fields) | Strict exit | p50 | p95 | Max | Median queue wait |
|---|---|---|---|---|---|---|---|---|
| Change requests | concurrent | 16 | 16 | 0 | 47.8 s | 85.3 s | 97.7 s | 34.6 s |
| Change requests | sequential | 16 | 16 | 0 | 9.5 s | 18.6 s | 18.6 s | 0.0 s |
| Gold | sequential | 20 | 20 | 0 | 21.7 s | 24.8 s | 30.9 s | 0.0 s |

**Median stage times for gold, sequential:**

| Stage | Time | Note |
|---|---|---|
| Acknowledgement | under 0.1 s | |
| Download | 0.27 s | |
| Open files (includes download) | 0.37 s | |
| Reading pages | 18.9 s | Azure |
| Policy fetch | 0.0 s | runs in parallel with reading; the policy was in the 6-hour cache. A cold SOAP policy read takes 2 to 6 s and is hidden behind reading |
| Clause reading | 1.0 s | |
| Rules and fraud | 0.01 s | |

**Page count**, app commit `a1a974a`, sequential (`data/latency_cases`, pages taken from pack claims, timing only, not scored):

| Pages | End to end | Reading | Estimated AI cost |
|---|---|---|---|
| 10 | 21.8 s | 20.9 s | ₹2.57 |
| 20 | 27.9 s | 24.4 s | ₹7.48 |
| 40 | 40.2 s | 36.7 s | ₹14.77 |

Pages are read in parallel, so time grows much more slowly than page count.

The p95 of about 205 s seen earlier came from 20 claims arriving at once on 3 worker slots. Sequentially, the same gold set takes 21.7 s at p50. Reports: `evals/reports/e2e_hook_*_final.json`.

## Earlier results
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
- The preview and Azure pilot are separate benchmarks. Capacity in [the runbook](RUNBOOK.md) remains a projection.

## Gates (fail CI)
`run_evals.py --check` fails on any gold or change case. `gates.py` fails on any changed client-pack or change result against the baseline manifest, or on a 2027 clause on a pre-2027 claim. `holdout_rules.py --check` and `fraud_cases.py --check` fail on any miss. `pytest` includes the hook schema and the financial invariants.
