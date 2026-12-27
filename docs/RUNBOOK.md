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

### Sizing gate before a broader rollout

The pilot has four job slots across two workers. The public batch measurements used two slots and included a concurrent import. Use [the measured waits](EVALUATION.md) when planning the next test. The 40-page serial result of 106.5 seconds says little about backlog at peak.

Before scaling, replay the expected 10–40 page mix in a separate database. Ramp from one active officer to five, then to the projected 2.5 pages per second. Track oldest queued time, per-page retries, 429s, memory, token use, p95 completion and outbox lag. Require the queue to drain after each burst, no duplicate core decisions, no unresolved mismatches and no unexplained changes against the historical gate. Pause expansion if any check fails. This load test is still outstanding.

## Independent evaluation pilot

Central India, rg-claimpilot, D2s v4 (2 vCPU and 8 GiB) in zone 1, 32 GB OS disk, separate 128 GB Standard SSD and static IP. Microsoft retail estimates checked on 27 December 2026 using the [retail API](https://learn.microsoft.com/rest/api/cost-management/retail-prices/azure-retail-prices). At 730 hours, Linux compute at $0.101/h is $73.73, E4 OS storage $2.64, E10 data storage $10.56 and IPv4 $3.65. Allow $91–99/month total for the small pilot including OS disk and light backup use. Taxes, heavy traffic, disk operations and AI may add cost. Recheck regional SKU restrictions, quota and prices before creating anything. Two workers share the VM with Mongo and the API. The original Bsv2 choice had zero family quota. D2as v7 passed preflight but allocation failed. The pilot uses SCSI. Confirm capacity at allocation time. This single-host topology has no failover. Separate always-on container replicas and managed persistence add operational and pricing requirements. Do not extrapolate the pilot VM to the full insurer workload.

1. An owner creates the empty pilot group and enables Compute, Storage and Network providers. Run deploy/pilot.ps1 with the subscription, public RSA key path and a unique DNS label. Run with -PreflightOnly to check regional quota, zone restrictions and group visibility without creating resources. The script checks quota and creates only the pilot network, web ingress and VM. It does not install the app or create role assignments. Only HTTP and HTTPS are open. Use an authorized private management channel. Never enable internet-wide SSH.
2. On Ubuntu, identify the new empty data disk by LUN and size. Format only that blank disk, mount by UUID at /srv/claimpilot in fstab, create /srv/claimpilot/mongo and require the mount before Docker starts. Install Docker Engine, Compose v2, Git and Caddy. Clone https://github.com/kingsonn/claimpilot.git into /srv/claimpilot/repo and check out the exact CI-passing SHA.
3. Install a mode 600 runtime .env through a private channel. Use DB_NAME=claimpilot_pilot, COOKIE_SECURE=true and the exact https origin for PUBLIC_BASE_URL and CORS_ORIGINS. Keep provisioning secrets off-host. Set PILOT_HOST to the Azure IP DNS name for the Caddy service and use deploy/Caddyfile. From the checkout run sh deploy/release.sh SHA DNS_NAME. Verify /api/version and readiness externally, TLS, login, worker processing, hook and sequential duplicates. Bootstrap and seed using the README commands with project claimpilot and both Compose files. Keep the evaluator open only for synthetic evaluation.
4. For updates take a backup first, check out a tested SHA and run the same release script. For rollback select the prior compatible SHA. Never remove the named volume. For an incompatible schema restore into a separate database first.

### Running pilot on 27 December 2026

The public hostname is claimpilot-starr-in.centralindia.cloudapp.azure.com. Caddy and an extra nginx proxy run outside the application Compose project. Keep the TLS data, proxy configuration and database on the mounted disk. The proxy admits five new evaluation submissions per minute with a burst of 45. This mitigates bursts but does not enforce an inference budget. Restrict evaluation to synthetic data. Close the anonymous hook when evaluation ends. A one-minute systemd timer checks worker readiness locally. External alerting is still needed.

The running host has a daily 20:33 UTC backup job. It compresses the pilot database except sessions and login attempts and writes to a private Central India storage container with a seven-day lifecycle policy. Monitor successful uploads and renew the create-only grant before expiry. The first off-host copy was restored into a separate namespace, with 76 ready claims, 334 pages, 668 GridFS files and 152 audit events matching. A restored officer session retrieved an image. This test used an idle database. For live recovery use a maintenance window, reconcile the core outbox and verify audit and file integrity before switching. Keep operational configuration separately.

### Backups and recovery

On the VM set COMPOSE_PROJECT_NAME=claimpilot and COMPOSE_FILE=docker-compose.yml:deploy/volume.yml. Schedule a daily maintenance window, stop web, API and workers after draining jobs and run the following from the repo on Linux. Secure the backup folder first. Use India-only encrypted storage for the off-host copy, retain seven daily backups, restrict access and alert on missed copies. These manual instructions cover new hosts and do not install the running pilot’s scheduled job.

~~~sh
umask 077
docker compose stop web api worker
docker compose exec -T mongo mongodump --db claimpilot_pilot --gzip --archive > /srv/claimpilot/backup.archive.gz
docker compose up -d
docker compose exec -T mongo mongorestore --gzip --archive --nsFrom='claimpilot_pilot.*' --nsTo='claimpilot_restore_test.*' < /srv/claimpilot/backup.archive.gz
~~~

Use a fresh restore target each drill. Check claim, page and GridFS counts, open a document, verify an audit chain and invalidate restored sessions before serving traffic. Never point restored workers at the live SOAP system until outbox reconciliation. For a clean local test database use a new Compose project, port and DB_NAME. Keep earlier volumes intact.
