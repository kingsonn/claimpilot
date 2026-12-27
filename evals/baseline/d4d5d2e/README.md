# Baseline: commit d4d5d2e, run 27 December 2026

Frozen results of the code before the hardening pass. Do not overwrite.

| File | Mode | Data |
|---|---|---|
| `pytest_tests.txt` | A unit | `tests/`: 122 passed (plus `backend/tests` without the live suite: 16 passed) |
| `run_evals.txt`, `eval_results.json` | B cached | gold 20, change requests 16, client pack 60 (`evals/cache/pack`, `evals/cache/change`) |
| `pack_manifest.json` | B cached | the result of each of the 76 claims, used by `evals/gates.py` |
| `cached_blind.json` | B cached | five blind layout sets, replayed from saved readings |
| `blind_cases*_results.json`, `stress_results.json`, `durability_results.json` | earlier live and robustness runs, copied as they were | |

Baseline numbers: gold 100% payable, decision and type, fraud P/R 1.0/1.0. Change requests 38% → 100% payable from the 2026 rules to the 2027 rules. Pack 60 of 60 unchanged by the release. Blind replays 44 of 44. Durability: 600 of 600, none twice. Pre-existing failures: none in these suites.
