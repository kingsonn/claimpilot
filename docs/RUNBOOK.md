# Runbook

## Health
- `GET /api/health`: the process is up and MongoDB answers. Used by Docker and the load balancer.
- `GET /api/health/ready`: reports queued and processing claims, the age of the oldest queued claim, failures in the last day, workers alive (each process reports every 15 s), core outbox states, whether AI calls are paused, and core call, retry and renewal counts. It returns **503 when claims are waiting and no worker is alive**.
- An empty queue with no workers still counts as "ok" for the API. `can_process_new_claims` says whether a new claim would be picked up. Use `?require_workers=true` (Docker CI does) to get 503 when no worker is alive.
- `GET /api/version` shows the running commit. It comes from `BUILD_COMMIT` (set by `docker compose build` from CI) or from `git rev-parse HEAD` in a checkout, with `uncommitted_backend_changes`.

## When something goes wrong
| Symptom | Cause | What to do |
|---|---|---|
| `workers_alive: 0` with claims queued | Worker container or process is down | `docker compose up -d worker`. Leases expire after 90 s and another worker takes the claim. Pages already read are not read again (page checkpoints) |
| `ai_paused: true`, or claims show "Retrying in Ns" | Azure is down or rate limited. The breaker pauses calls for 30 s after 3 failures | Nothing. Claims retry up to 4 times with backoff. When Azure is blocked or unavailable for good, the plain-code reader is used and the claim goes to an officer |
| Claim `failed` | Bad file (password PDF, not an image) or 4 failed tries | Officer adds papers or presses Reprocess. The audit trail keeps the error |
| `core_outbox.needs_check > 0` | The core answered a status we do not know, or stayed "processing" for 10 checks | Look at the claim (Core answer needs a check), then press Try again |
| `mismatch` | Core reference or amount differs from what we sent | Do not resend by hand. Compare in the core, then press Try again. The same RequestId is used, so the core returns the first result |
| Session expired | Normal: the core expires sessions after 5 min or 25 calls | Renewed by itself (24 calls or 280 s, or on `SESSION_EXPIRED`) |

## Recovery guarantees (tested)
- Worker killed mid-claim: `evals/durability.py` (600 claims, kill at 301) finished 600, none twice, all amounts right (re-run 27 Dec 2026).
- A crash between saving a decision and queueing it: `rescue_decisions` re-queues it after 60 s. The outbox id is `<claim>-v<version>` and is also the RequestId, so a retry never makes a second submission.
- A response timeout after a successful submission: the retry uses the same RequestId, and the sandbox returns the first result.
- Two officers on one claim: version check, and the second gets 409 (`test_sum_insured_race.py`, plus the concurrent sign-off check from 26 Dec).
- Sum insured across claims on one policy: decisions take a per-policy lock (`only_one`) before checking what is left of the policy year.

## Capacity (projection, not measured in production)
| Item | Figure | Basis |
|---|---|---|
| Claims | 40,000 a month, about 1,820 a working day (22 days) | brief |
| Pages | 10 to 40 a claim, about 25 on average, so 1,000,000 a month and about 45,000 a working day | brief |
| Peak | 2× average over a 10-hour day, about 2.5 pages a second | assumption |
| Azure calls | 1 to 2 per page (a hard page is read again by the stronger model) | code |
| Per-page latency | p50 4.0 s, p95 17.4 s | measured, `eval_results.json` |
| Concurrent calls needed at peak | 2.5 pages/s × 17 s at p95 ≈ **45 in flight**. That is about 15 worker slots at 3 pages each, so 5 worker processes with `WORKER_CONCURRENCY=3` | projection |
| AI cost | ₹1.46 per claim at about 3.9 pages, so roughly ₹0.37 a page and **₹3.7 lakh a month** at 25 pages a claim | **estimated** from list prices |
| Storage | About 200 KB per page image plus the original file, about 0.4 TB a month | estimate |

The model quota (tokens per minute) has to be ordered for the peak. Measure tokens per page in week 1 of the pilot before ordering.
