# Rule assumptions

Every place where the brief, the policy wording and the client's gold labels do not settle a rule. For each one: what the code does, why, and how to change it.

## A1. When "approve" means approve (approval share)
**The conflict.** The brief says approve = pay in full. The client's gold set labels six claims `approve` although less than the bill is paid:

| Claim | Billed | Payable | Share | Gold label |
|---|---|---|---|---|
| CLM001 | 51,950 | 51,300 | 98.75% | approve |
| CLM004 | 35,950 | 35,700 | 99.30% | approve |
| CLM006 | 85,600 | 84,400 | 98.60% | approve |
| CLM007 | 84,900 | 83,900 | 98.82% | approve |
| CLM011 | 114,750 | 114,500 | 99.78% | approve |
| CLM017 | 133,450 | 131,400 | 98.46% | approve |
| CLM002 | 32,900 | 29,900 | 90.88% | **partial** |

**What explains the labels** (`python evals/approval_threshold.py`, report in `evals/reports/approval_threshold.json`):
- A share threshold anywhere between 90.88% and 98.46% explains all 18 paying gold claims.
- "Pay in full only" gets 6 of the 18 wrong.
- "Only non-payable items were deducted" gets CLM002 wrong: CLM002 also has only clause 5.1 deductions, yet it is `partial`. So the deduction type does not explain the labels. The size of the cut does.
- The policy wording says nothing about decision labels.

**What the code does.** Approve when payable ≥ 95% of the billed lines, otherwise partial (`rules.APPROVE_RATIO`). An admin can change the share between 50% and 100% on the Team page. A reason is required, and every change is in the audit trail. The share only changes the label. `test_share_never_changes_rupees_*` checks that the payable amount never changes. The share in force is stored on each result (`approve_share_pct`) and in the `adjudicated` and decision audit events. The hook, the workbench and the simulator all call the same `rules.adjudicate`.

**To defend it.** We kept the behaviour the client's own labelled data shows. We wrote the written definition down as a discovery question. One setting switches to the brief's wording (100%). With that setting the engine scores 14 of 20 on gold decisions, and payable amounts do not change.

## A2. Sum insured is applied after co-pay
Clause 1.3: "Sum insured is the maximum amount payable in a policy year". Clause 6.1 and the change request put co-pay "after all other deductions and sub-limits". We read the sum insured as a cap on the amount paid, not as a sub-limit. Co-pay is worked on the eligible bill, then the payment is capped. Example: ₹1,00,000 eligible, Senior, non-network, sum insured ₹50,000. 30% co-pay gives ₹70,000, capped to **₹50,000**. The other reading would give ₹35,000. This is unchanged from the first release, and `test_sum_insured_caps_the_amount_after_copay` pins it. Confirm it with Starr. If they choose the other order, it is a single dated `Ruleset` change.

## A3. Day-care: three separate layers
| Layer | What it is | Dated by | Code |
|---|---|---|---|
| **A. Historical financial rules** | Room-rent limits, proportional deduction, non-payables, waiting periods, sub-limits, age co-pay, sum insured | `Ruleset("2026.1")`, admissions before 1 Jan 2027 | `rules.RULESETS[0]` |
| **B. The 2027 change (M7)** | Day-care classification, no room cap on day-care, network co-pay +15% capped at 30% | `Ruleset("2027.1")`, admissions from 1 Jan 2027 | `rules.RULESETS[1]` |
| **C. Eligibility quality check** | Is a listed day-care procedure shown as *done*? | `ELIGIBILITY_CHECKS = "2026-12-27-context-v2"`, stored on every result and in the `adjudicated` audit event | `rules.procedure_evidence` |

- **Classification (B)** is exactly as the change request says. From 1 Jan 2027 a claim is `daycare` if the discharge summary says "day care" or "day-care", or if admission and discharge are on the same date. Eligibility never changes the claim type.
- **Eligibility (C)** reads the procedure field, the discharge summary and the bill lines.
  - Each mention of cataract surgery, dialysis, chemotherapy, lithotripsy, tonsillectomy or endoscopy is placed in one of these states: performed, planned, cancelled or postponed, not done (including refused, ruled out, withheld and "not required"), history only, or a bare mention.
  - The last cue in the clause decides the state. "Planned but later cancelled" counts as cancelled. "Postponed yesterday and completed today" counts as performed.
  - "After" or "following" the procedure means it was done ("No complications after dialysis"). A bare "no" only counts straight before the procedure ("No dialysis required"), not anywhere near it.
  - A procedure field or treatment charge can document abbreviated care. History or plans alone override an unqualified label. A discharge mention alone is insufficient.
- **Outcome.** The claim is eligible when treatment is performed or supported by treatment documentation, and nothing says it was not done or was cancelled.
  - If one place shows the procedure done and another says not done or cancelled, the claim goes to `query`: "papers disagree".
  - Planned, cancelled, not done, history only, or no procedure named also send the claim to `query`, with the reason.
  - Eligibility never rejects a claim, and it never changes rupees. Exclusions such as waiting periods still decide first. No new hook field was added.
- A comma-separated part with no procedure of its own applies to the procedure just before it ("Dialysis, not done" and "Chemotherapy cycle 3, deferred" both count as not done). "Not ... given", "could not be given", "did not undergo" and "not needed, necessary or possible" count as not done.
- **Known conservative case:** "Dialysis performed but patient refused second session" goes to `query`, because the last cue is "refused". An officer resolves it.
- **Before and after**, `python evals/daycare_edge_cases.py`: the rules at `9db34d9` got 13 of 29 wording cases right. Now 29 of 29. The 6 procedures each have a done case, a not-done case and a disagreement case in `tests/test_daycare_context.py`.

### What changed for pre-2027 claims, stated plainly
- **Financial rules (A) are unchanged.**
  - A pre-2027 claim never gets a 2027 clause. The gate checks all 76 cached claims, and the invariant and boundary tests check it too.
  - Decided claims are never recomputed.
- **The quality check (C) does change some pre-2027 recommendations, on purpose.**
  - A **same-day** stay before 2027 with no listed procedure shown as done is now `query` (clause 1.1 needs 24 hours unless the procedure is in Annexure II). Before 27 Dec 2026 such a claim got a note and could be `approve`.
  - The same applies when the papers say the procedure was not done, was cancelled, or is history only. Before 28 Dec those counted as done.
  - Longer stays are not touched.
- **Evidence is limited.** No claim in the 60-claim client pack, the 16 change cases or the 44 blind cases is a same-day stay with a missing or negated procedure. So the gate's "0 of 76 changed" does **not** prove that every possible historical claim keeps its recommendation. It proves the cases we hold did.
- **Claims already in the queue** get the checks in force when a worker reads them. The money comes from the admission-date ruleset either way. Each result stores `eligibility_checks`, so an officer or auditor can see which checks applied.

## A4. Discharge date in the hook is the inferred one when the printed one is impossible
The client's gold label for CLM016 is discharge `2026-10-17`, but the papers print `2026-10-14`, which is before admission. The client's label matches the date worked out from the stated length of stay. So the hook returns `inferred` when there is one, and the printed value otherwise. Both are stored separately (`fields.discharge_date.printed` and `.inferred`). The `impossible_dates` flag is still raised, and the workbench shows both dates.

## A5. Duplicate bills need corroboration
The same bill number at a different hospital, or a different patient on an identical package bill, is no longer called a duplicate. The bill is a duplicate when:
- the content fingerprint matches (same hospital, admission date and line amounts) and the patient is not contradicted; or
- the bill number matches and at least one of patient, admission date or total also matches, and neither the hospital nor the patient contradicts.

Look-alikes are shown as advice on the claim and not sent as the client flag. Older index rows that lack the new fields still match on number, as before.

## A6. Unknown network status
From 2027, an unknown network status sends the claim to `query` and is never assumed false. The hook's explicit `network: false` is kept as false. An officer can set it, and an admin can store it on the hospital record.

## A7. Hospital discount
A discount printed on the bill is shared across what is payable, in proportion (clause 2.1, "incurred"). This is unchanged.
