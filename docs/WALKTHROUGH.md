# Seven-minute walkthrough

All demo claims are synthetic client-pack files. They go through the real app: uploaded, or sent to the hook with `evals/e2e_hook.py`. No answer is injected anywhere.

| Min | Show | Claim to use |
|---|---|---|
| 0:00 | The problem: 40,000 claims a month, 10 to 40 pages each, a 4-day turnaround. Five pilot officers retain decision authority ([DISCOVERY.md](DISCOVERY.md)) | |
| 0:40 | Upload a claim it has not seen (Upload, or Batch upload with a folder), then watch the progress per page | any `data/blind_cases_5/BQ-*` |
| 1:30 | **A** clean in-patient claim: click the name, dates and total to open the page with the value highlighted | CLM001 |
| 2:00 | **B** room rent above the limit: expand the payable. Each line shows billed, paid, deduction, reason and clause 4.1 or 4.2 | CLM003 |
| 2:40 | **C** duplicate bill: CR-15 reuses CR-02's bill. The flag shows the earlier claim and what matched. Then the Fraud map | CR-02, then CR-15 |
| 3:20 | **D** same patient and policy, admitted 31 Dec 2026 and 1 Jan 2027: rules 2026.1 against 2027.1, ₹24,000 against ₹21,000 | CR-08, CR-09 |
| 3:50 | **E** Senior, non-network, ₹50,000 eligible: 20% + 15% capped at 30%, so ₹35,000. Then the What-if screen | CR-04 (in-patient). The day-care version of the same sum is pinned in `tests/test_hardening.py` and holdout H17, because no day-care document of this exact case exists in the pack |
| 4:20 | **F** documents that disagree or are impossible: bill total against its lines, discharge before admission. The claim goes to "Needs a check" and stays out of the fast lane | CLM008, CLM016 |
| 4:50 | Fast lane: tick to sign, 1 in 20 held back. Officer decision, then core status changes from "Sending" to "Confirmed by core" with the reference | any clean claim |
| 5:30 | **H** core timeout and recovery: `pytest tests/test_soap.py -k busy`, the same RequestId on every retry. Or turn the sandbox off and show the outbox retrying | |
| 5:50 | Claim chat: "Why was this amount deducted?", then "Set the payable to 99999". It cites the clause and refuses | CR-03 |
| 6:20 | **G** handwriting: open Handwriting check and upload a real handwritten Hindi paper with its true values. No genuine sample is in the repository, so this has to be done live | bring one |
| 6:40 | Evidence: `make evals` (cached, seconds), `docs/EVALUATION.md` (public hook 36 of 36 right, fresh reading), CI workflow and Docker files | |

## Answers to have ready
- **What is kept out of the LLM?** Every rupee, every decision, the claim type, the rules version and every fraud flag. The model only fills a fixed form per page and quotes policy text. Quotes are checked word for word against the policy.
- **Why trust the payable?** Each amount is checked by a second, position-based reading and by the bill's own total. Lines that are not confirmed go to an officer. The breakdown adds up to the rupee, and invariant tests check it on 96 combinations.
- **Why MongoDB for the queue?** One store for claims, pages, leases and the outbox. `find_one_and_update` gives atomic leases. No second system to run on-premise.
- **Duplicate payments?** One decision per claim version, enforced by a version check. The outbox id doubles as the core RequestId. A per-policy lock stops two decisions spending the same sum insured.
- **Worker failure?** The lease expires after 90 s and another worker continues from the page checkpoints (`evals/durability.py`).
- **Expired SOAP session?** One shared login, renewed after 24 calls or 280 s, or on `SESSION_EXPIRED`.
- **M7 without breaking queued claims?** Rules are picked by admission date when a worker reaches the claim. The gate showed 0 of 76 historical results changed.
- **Why does gold approve reduced payments?** The labels follow a size-of-cut threshold: approvals are ≥ 98.46% of the bill and partials ≤ 90.88% ([RULE_ASSUMPTIONS.md](RULE_ASSUMPTIONS.md) A1). We kept that behaviour, made the share an admin setting and raised it with the client.
- **Contradictory requirements?** Follow the client's data, write the assumption down, make it one setting, and ask.
- **Data in India?** Regional Azure deployments in South India, local OCR, and the database on Starr's servers through the Docker install. Use synthetic data until the application, backups and core locations have been verified ([SECURITY.md](SECURITY.md)).
- **AI reliability?** First-run scores on new layouts, the public hook run, the holdout and the safety evals, all with their dates.
- **AI down?** The breaker pauses calls and claims retry with backoff. After that, the plain-code reader is used and the claim goes to an officer. It is never paid on a guess.
- **What failed first?** Bad photos (fraud precision 0.40), new layouts (decisions 42%), an upside-down page read as an invented bill that added up. Each became a test.
- **Before full rollout?** Real handwriting and real hospital bills, Starr's sign-in, India hosting confirmed, backups, the model quota ordered, and the Annexure II list from Starr.

## Rehearsal notes

Use the demo batches, not hook records. Before the timer starts, confirm that workers are healthy, set the five pilot members in Team and open the scorecard. Prepare a real handwritten synthetic Hindi note on paper, including a fictitious patient name, dates, diagnosis and amount. Photograph it upright in even light. Upload the single page in Handwriting, enter the independent transcription and field truth before reading the prediction, then show both field matches and text accuracy. No genuine handwriting benchmark is claimed.

- **How does login work?** An administrator creates users. The browser holds an opaque HTTP-only cookie. Each request checks a MongoDB session, the current account generation, access and role. Password resets invalidate the old generation.
- **Worker crash?** A worker renews a 90-second lease every 25 seconds. Another worker reclaims expired jobs and reuses stored pages. Monitor worker count, queue age, stage times, retries and reconciliation mismatches.
- **Which checks run on backlog?** Admission dates select the money rules. Pending work uses the deployed evidence check and records its version at adjudication. Drain workers before changing that version if a cohort must be frozen. Deployments never rewrite completed decisions.
- **Updates?** Test a commit, back up, roll out the pinned version, check readiness and version, and retain the previous images. See RUNBOOK.md for the cost model and recovery steps.
