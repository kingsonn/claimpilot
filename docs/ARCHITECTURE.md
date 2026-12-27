# Architecture

See the [data model, trade-offs and interface names](../ARCHITECTURE.md) for the submission overview.

```mermaid
flowchart LR
  U[Officer upload] --> Q
  H[Test hook] --> Q[(Queue in MongoDB)]
  Q --> W[Workers]
  W --> P[Open and straighten pages]
  P --> V[Azure vision, South India]
  V --> O[Second reading by position, on our server]
  O --> M[Merge into one claim]
  C[Core system, SOAP] -->|policy| R
  M --> L[Azure reads policy wording, quotes checked]
  L --> R[Rules engine, no AI]
  M --> F[Fraud signals]
  R --> B[Officer workbench]
  F --> B
  B -->|decision| X[(Outbox)] --> C
  B --> A[(Audit trail)]
  W --> A
```

## Who decides what
| Step | Done by | Why |
|---|---|---|
| Reading a page | AI | Only a model can read a tilted photo or handwriting |
| Matching unusual wording ("renal calculus" is kidney stones) | AI, choosing from a fixed list, with a quote that must exist in the policy | Needs medical language, but not free choice |
| Limits, shares, waiting periods, co-pay, totals, approve or reject | Code | Must be the same every time and testable |
| Fraud signals | Code | An accusation needs a reason a person can check |
| Final decision | Officer | Accountability |

## When something fails
| Failure | What happens |
|---|---|
| Worker stops in the middle | Its hold on the claim ends after 90 seconds and another worker continues. Pages already read are not read again |
| Azure is busy or down | Up to 5 tries per call, then the claim waits 5, 10, then 20 seconds. From the third round (the fourth if Azure is only busy) plain code reads the typed pages and the claim goes to an officer, marked as read by the backup, with a "Read again with AI" button. After three outages in a row, calls pause for 30 seconds |
| Azure's safety filter refuses a page | No retry. The backup reads that page and an officer checks it |
| AI is down during chat or a letter | Chat gives the facts from the rules result. Letters use fixed English and Hindi wording |
| One file is damaged | The rest is read and the claim goes to an officer |
| Core session expires (25 calls or 5 minutes) | We renew at 24 calls or 280 seconds, and log in again if the core says so. Many callers share one login |
| Core is busy | Waits and tries again, longer each time |
| Reply is lost after a decision was sent | Sent again with the same `RequestId`, so the core returns the first result |
| Server stops between saving and sending a decision | A check every minute finds it and sends it |
| Core shows a different amount from ours | After each submission we read the status back. A difference is shown to the officer |
| Two officers decide the same claim | The second one is told it changed. Nothing is overwritten |

## Scaling to 40,000 claims a month
- Reading and serving are separate. `RUN_WORKERS=false` makes an API-only process, and `python -m copilot.worker` runs a reader. Add readers as the queue grows. They share work through the database.
- 36,000 pages in a 10-hour day is one page a second. The local reading takes about 2.5 seconds of one processor core per page and is skipped for prescriptions and lab reports, so plan for 2 cores, and double that for peaks. A reader needs about 600 MB of memory.
- Azure is the real limit. A page uses about 2,500 tokens, so one page a second needs about 150,000 tokens a minute for the small model. The current limit is 200,000. The stronger model is limited to 50,000 and needs a higher quota before full rollout.
- This is a calculation, not a load test. A load test belongs in pilot week 1.

## Guardrails around the AI
All in `guard.py`, in plain code.
- **Text aimed at the AI.** Each page is searched in English and Hindi, in the AI's copy and in the local reader's copy. A hit stops the automatic suggestion, warns the officer, and counts only charges that the second reader also finds. The test hook's `fraud_flags` keeps to the client's four names, so this shows there only as decision `query`.
- **What goes in.** Such text is cut out before page text reaches the chat or clause prompts.
- **What comes out.** Impossible amounts fail the reading. An accident is accepted only if the page has accident words. A chat answer or letter with a figure that is not in the claim is not shown. Letters may not mention fraud or other claims.
- **Limits.** 20 questions and 10 letters a minute per person.
- A pattern list cannot catch every trick. The main protection is that the AI cannot approve or pay anything.

## Security
- Every officer route checks the sign-in, and the role is read from the database on each request. Admin pages answer 403 to officers.
- Links sent to the test hook may not point to private addresses, including after a redirect. Files are limited in size and type.
- Audit events are chained: each holds a fingerprint of the one before. A changed or removed event in the middle shows on the claim. Someone with full database access could rebuild a whole chain, so copy the log daily to write-once storage in production.
- The app never deletes claims, pages or audit events. Agree how long to keep them with Starr Health.
- The test hook has no sign-in, because the brief fixes its contract. Turn it off outside testing.
