# Test matrix

| Area | Where | Kind |
|---|---|---|
| Approval share boundaries (100%, 99.99%, 98%, exactly 95%, just under, 50%), zero payable, missing date | `tests/test_hardening.py` | unit |
| Share never changes rupees (discount, age co-pay, network co-pay, combined) | `tests/test_hardening.py` | unit |
| Day-care eligibility: 15 procedure, diagnosis-only, negation and planned cases; bill line as evidence; pre-2027 same-day; exclusions win | `tests/test_hardening.py` | unit |
| M7 boundary: 31 Dec, 1 Jan, a stay across the cut-off, invalid date, processing date ignored | `tests/test_hardening.py`, `tests/test_rules.py` | unit |
| Co-pay table (Smart 60 and 61, Senior, Family, network on and off), 30% cap, client example ₹35,000 | `tests/test_hardening.py` | unit |
| Sum insured after co-pay; cataract limit before co-pay | `tests/test_hardening.py` | unit |
| Financial invariants on a 96-case grid: never negative, ≤ bill and sum insured, lines reconcile, steps add up, repeatable, no room cap on day-care | `tests/test_hardening.py` | parameterised |
| Duplicates: same number at two hospitals, same package for two patients, real copies, legacy index rows | `tests/test_hardening.py`, `evals/fraud_cases.py` | unit and eval |
| Core reconciliation states | `tests/test_hardening.py` | unit |
| SOAP session expiry, busy and timeout retry with the same RequestId, shared login, unknown policy | `tests/test_soap.py` | mocked |
| Hook HTTP: false network kept, public https URL behind a proxy, `PUBLIC_BASE_URL`, disabled hook, bad bodies, every status shape, exact keys and types | `tests/test_hardening.py`, `tests/test_hook.py` | contract |
| Sum insured race between parallel decisions | `tests/test_sum_insured_race.py` | concurrency |
| Guardrails, fallback reader, Hindi reasons for every rule text | `tests/test_safety.py` | unit |
| Layouts, page direction, fast lane | `tests/test_layouts.py`, `tests/test_upright.py`, `tests/test_fastlane.py` | unit |
| Approval share, handwriting score | `tests/test_settings.py` | unit |
| Historical hosted integration only, superseded for local auth by tests/test_local_auth.py | `backend/tests/test_iter4_features.py` | integration (live preview) |
| Gold 20, change 16, pack 60 regression and baseline gate | `evals/run_evals.py --check`, `evals/gates.py` | cached |
| Five blind layout sets | `evals/replay_blind.py` | cached |
| Public hook end to end, fresh reading | `evals/e2e_hook.py` | deployed |
| Worker crash | `evals/durability.py` | robustness |
| Claim chat questions (11) | `evals/chat_checks.py` | live AI |
| Dataset completeness, false approvals, field F1, UTF-8 and malformed HTTP replies | `tests/test_e2e_eval.py` | offline |
| Public application and hook validation | `evals/check_public.py` | HTTPS, no inference |
| Admin and officer sessions, navigation and logout | `evals/browser_smoke.py` | local Chrome and isolated Docker |
| Portrait and landscape bill reading | `evals/layout_probe.py` | isolated worker, paid Azure inference |
