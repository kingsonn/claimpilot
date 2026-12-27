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

## A3. Day-care eligibility is separate from day-care classification
- **Classification (M7, from 1 Jan 2027):** `daycare` if the discharge summary says "day care" or "day-care", or admission and discharge fall on the same date. This is unchanged.
- **Eligibility:** a listed day-care procedure must be shown as *done*. That means the procedure field, the discharge summary or a bill line names it: cataract surgery (phaco, SICS, IOL), dialysis, chemotherapy, lithotripsy (ESWL, RIRS), tonsillectomy, or endoscopy (OGD, colonoscopy and similar).
  - A diagnosis alone is not proof. "Kidney stones" is not lithotripsy, and "tonsillitis" is not tonsillectomy.
  - "Advised", "planned", "scheduled", "not done" and "next" around the word do not count.
- **Outcome when not shown:** `query`, with the reason "confirm the procedure against Annexure II". The claim is never rejected for this, because Annexure II was not in the pack. An exclusion (waiting period, excluded treatment) still decides first.
- **Same-day stays before 2027:** they stay `inpatient`, as the M7 cut-off requires. Clause 1.1 needs 24 hours unless the procedure is in Annexure II, so a same-day stay with no listed procedure now goes to `query`. Before this release it only added a note. No claim in the client pack or our earlier sets is affected (`evals/gates.py`: 0 changes in 76 results).
- **Timestamps:** stays are compared by calendar date, because the pack has no admission times. A stay that crosses midnight is not treated as 24 hours. No time is ever invented.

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
