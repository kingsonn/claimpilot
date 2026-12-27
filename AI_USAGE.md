# AI usage log

This retrospective log covers development assistance and runtime inference. It summarizes verified work. A complete historical prompt transcript and per-request provider invoices are unavailable.

## Development assistance

| Date | Tool and task | Verification |
|---|---|---|
| 27 Dec 2026 | OpenAI Codex helped replace the hosted login, isolate claim histories, refine day-care evidence checks and prepare deployment scripts. | Local MongoDB tests, cached rules gates, Docker startup, Azure readiness, restore and role tests. [PR 1](https://github.com/kingsonn/claimpilot/pull/1) |
| 27 Dec 2026 | Codex helped improve evaluator metrics, handle malformed responses, fix Windows UTF-8 loading, create synthetic layouts and write operator guidance. | 523 Python tests, isolated Chrome sessions and two fresh layout checks. [PR 2](https://github.com/kingsonn/claimpilot/pull/2) |
| 27 Dec 2026 | Codex reviewed the submission checklist, tested the live officer role, checked repository history and prepared the root configuration and architecture documents. | Fresh Chrome context, protected route checks, Git scans and documentation checks. |

## Runtime models

| Deployment | Purpose | Control |
|---|---|---|
| claims-vision-in · GPT-4.1 mini | First reading of document pages into structured fields | Page references, local OCR positions and consistency checks |
| claims-gpt4o-in · GPT-4o | Difficult pages, Hindi, second readings, policy language and claim chat | Checked quotations, limited context, deterministic recalculation and officer review |

The pilot uses regional South India deployments. Models do not set the payable amount, issue a final decision or send a SOAP transaction. The rules engine applies admission-date versions, caps, waiting periods, exclusions and co-pay. Officers own final actions. [Implementation details](docs/ARCHITECTURE.md) and [residency limits](docs/SECURITY.md) explain the safeguards.

## Inference measurements

| 27 Dec 2026 run | Cases | Estimated INR |
|---|---:|---:|
| [Public M7](evals/reports/e2e_hook_change_concurrent_pilot27.json) | 16 | 11.635 |
| [Public gold](evals/reports/e2e_hook_gold_concurrent_pilot27.json) | 20 | 38.182 |
| [Public timing only](evals/reports/e2e_hook_latency_sequential_pilot27.json) | 3 | 22.648 |
| [Isolated serial rerun and layout tests](docs/EVALUATION.md) | 5 + 2 | 4.129 |

These rows cover selected runs. The first three total ₹72.465. [AI accounting](backend/copilot/ai.py) uses input and output token counts, configured per-million prices and ₹90 per USD. Costs are estimates. Cached replays reuse saved readings and do not measure fresh inference. Genuine handwritten Hindi accuracy and hidden-case performance remain unmeasured.
