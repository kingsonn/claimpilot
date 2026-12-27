# Security and data residency

## Residency: what is confirmed, recommended or unverified
| Data flow | Azure evaluation pilot | Status | Production recommendation |
|---|---|---|---|
| Page images and text sent to the AI | Azure OpenAI resource `meghna-ai-in`, deployments `claims-vision-in` and `claims-gpt4o-in` | Management API verified South India and Standard deployments on 27 Dec 2026. Both returned synthetic responses. | Confirm the region and the deployment type (Standard, not Global or Data Zone) in the portal. Turn off abuse-monitoring human review |
| Documents, readings, results, audit | Private MongoDB and GridFS on persistent Central India SSD | Synthetic pilot | Separate the database failure domain and review access |
| Local OCR (word positions) | Runs inside the API and worker processes | No outside call | Same |
| Backups | Daily compressed dump and private Central India Blob copy | Seven-day rotation and first restore verified | Alert on missed uploads, renew the scoped grant, test recovery regularly |
| Logs | Supervisor or container stdout. Claim ids and errors are logged, not page text. Signed URL query strings are not logged by the app | Location follows the host | Ship to an Indian log store |
| Officer sign-in | Local MongoDB accounts and session hashes | Central India | Use the insurer's identity provider for production |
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
- Role and access are read from the database on every request. Administrators provision accounts. Password resets and disabling access invalidate every existing session.
- Claim chat sees only the one claim it is opened on, and its answers cannot change any value. The chat and letter endpoints are rate limited per officer.

## Evaluator file links
`download.py` accepts only http and https. Every hop, redirects included, must resolve to a public address. Files are capped at 30 MB and 60 pages, with timeouts and up to 3 tries, and the content type is checked from the bytes. One gap remains: DNS is resolved again by the HTTP client after the check, so a rebinding attack could still reach a private address. Fixing it means pinning the address. Accepted for the demo.

## Secrets
Runtime settings come from the operator's private environment. The example file contains placeholders. The app receives inference and SOAP credentials, never Azure provisioning credentials. Keep uploads in GridFS, disable the public hook after evaluation and treat returned status URLs as confidential.
