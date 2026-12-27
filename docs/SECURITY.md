# Security and data residency

## Residency: what is confirmed, recommended or unverified
| Data flow | Today (hosted demo) | Status | Production recommendation |
|---|---|---|---|
| Page images and text sent to the AI | Azure OpenAI resource `meghna-ai-in`, deployments `claims-vision-in` and `claims-gpt4o-in` | The earlier session recorded South India with regional Standard deployments. **Not re-checked in the Azure portal on 27 Dec 2026.** A resource name proves nothing | Confirm the region and the deployment type (Standard, not Global or Data Zone) in the portal. Turn off abuse-monitoring human review |
| Documents, readings, results, audit | MongoDB on the hosting box (GridFS for files) | Hosting region of the Emergent preview **not confirmed**. It holds synthetic claims only | Docker install on Starr's servers or an Indian cloud region |
| Local OCR (word positions) | Runs inside the API and worker processes | No outside call | Same |
| Backups | None configured in the demo | **Gap** | Daily `mongodump` to storage in India, encrypted |
| Logs | Supervisor or container stdout. Claim ids and errors are logged, not page text. Signed URL query strings are not logged by the app | Location follows the host | Ship to an Indian log store |
| Sign-in (names and emails of officers) | Clerk, outside India. No claim data is sent there | Confirmed design | Replace with Starr's own identity provider |
| Core SOAP | Client sandbox behind CloudFront | Sandbox only | Starr's core inside its own network |

Use only synthetic claims anywhere residency is not confirmed.

## Who can do what
| Action | Officer | Admin | No sign-in |
|---|---|---|---|
| Queue, claim, page images, chat, decisions, overrides (reason required), field fixes | yes (shared desk, every claim) | yes | 401 |
| Hospital network list, team and invites, approval share, audit log | no (403) | yes | 401 |
| `/api/eval/*` hook and its synthetic fixtures | only when `EVAL_HOOK_ENABLED=true`, otherwise 404 | | open when enabled |
| `/api/health`, `/api/health/ready` | open, counts only, no claim data | | open |

- Turning the hook on does not open any officer API. `test_hardening.py` checks that the hook answers 404 when it is off. A curl check showed that `/api/claims` without a token returns 401 while the hook is on.
- The fixture route serves files only from the synthetic sets under `data/` (path checked, `..` refused) and only while the hook is on.
- Role and access are read from the database on every request. Sign-up is by invitation.
- Claim chat sees only the one claim it is opened on, and its answers cannot change any value. The chat and letter endpoints are rate limited per officer.

## Evaluator file links
`download.py` accepts only http and https. Every hop, redirects included, must resolve to a public address. Files are capped at 30 MB and 60 pages, with timeouts and up to 3 tries, and the content type is checked from the bytes. One gap remains: DNS is resolved again by the HTTP client after the check, so a rebinding attack could still reach a private address. Fixing it means pinning the address. Accepted for the demo.

## Secrets
Keys are environment variables only: Azure, core, Clerk, Mongo. `deploy/env.example` has empty values. No key is in the repository or in the images, because `.dockerignore` excludes `.env`. The handwriting and claim files are stored in the database, not on disk.
