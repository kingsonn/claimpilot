# ClaimPilot architecture

The pilot separates anonymous synthetic evaluation from an authenticated officer workbench. Both use the same extraction and financial rules. A hook result is a recommendation. Only an officer can submit a decision to the core.

## Diagram

```mermaid
flowchart TD
    E[Automated client] -->|POST /api/eval/claims| A[FastAPI]
    E -->|GET status_url| A
    O[Officer in React] -->|Session cookie| A
    A --> M[(MongoDB jobs and GridFS)]
    M --> W[Leased worker]
    W --> V[Local OCR and regional Azure vision]
    V --> F[Fields and source evidence]
    F --> R[Admission-date rules and fraud checks]
    W -->|GetPolicy| S[SOAP sandbox]
    S -->|Policy facts| R
    R -->|Recommendation and citations| M
    M -->|Evidence and reasons| O
    O -->|Decision or reasoned override| X[(Decision outbox)]
    X -->|SubmitClaimDecision and GetClaimStatus| S
    W --> L[(Audit events)]
    X --> L
```

## Data model

| Collection | Relationship and purpose |
|---|---|
| claims | Internal run ID identifies one submission. Client claim number and scope distinguish resubmissions from unrelated work. Stores status, lease, policy, evidence, rules version, result and officer action. |
| pages, blobs.files, blobs.chunks | Each page belongs to a claim. A unique claim and page index supports restart. GridFS stores original documents and page images. Extracted fields retain page references. |
| bill_index | Bill keys and fingerprints point back to claims for duplicate checks. Demo, desk and evaluator scopes stay separate. |
| policies, hospitals, settings | Policy data, network membership and configurable decision settings. Each result records the applied approval share. |
| audit | Unique claim and sequence number with a previous hash. Each event records actor, action, time and details. Hash chaining detects edits but cannot prevent a privileged rewrite of the entire chain. |
| outbox | Links pending decisions to claims and tracks delivery, retry and reconciliation. Stable RequestId supports safe retries. |
| users, sessions, attempts | Roles, password hashes, expiring session digests and sign-in throttles. A password reset invalidates previous sessions. |
| workers, locks | Worker liveness and coordination. Readiness reports whether new jobs can be processed. |

See [indexes and persistence](backend/copilot/store.py), [processing](backend/copilot/pipeline.py) and [access control](backend/copilot/access.py).

## Trade-offs

- MongoDB leases and checkpoints keep the pilot install small and recoverable. Workers share disk and CPU with the database. One Central India VM leaves a single failure domain. [Capacity and recovery](docs/RUNBOOK.md) cover the next scaling test.
- Models interpret layout and policy text. Deterministic rules own rupees and eligibility, with a review path for missing or conflicting evidence. This keeps decisions reproducible but requires versioned policy maintenance.
- Anonymous hook access supports the supplied evaluator. Rate limits reduce bursts. Anyone with a valid status URL can read that result, so use only synthetic data and keep the URL private.
- SOAP runs through an outbox because sessions expire and replies can be delayed. The workbench may show a pending state while reconciliation completes.

## Contract and rollout

The exact hook routes are `POST /api/eval/claims` and `GET /api/eval/claims/{run_id}`. Follow the returned `status_url`. The enable flag is `EVAL_HOOK_ENABLED`. M7 adds `claim_type` to the result. The [SOAP adapter](backend/copilot/soap_core.py) uses `Login`, `GetPolicy`, `SubmitClaimDecision` and `GetClaimStatus`.

[Failure handling](docs/ARCHITECTURE.md) · [Backlog and cutover](docs/ROLLOUT.md) · [Data residency](docs/SECURITY.md) · [Evaluator contract](docs/EVALUATOR.md)
