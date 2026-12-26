# Discovery, pilot and rollout

## The problem
40,000 claims a month, 10 to 40 pages each, 4 days to answer. An officer spends most of that time finding numbers and checking them against a policy, and little of it on judgement. The copilot does the finding and the sums. The officer keeps the judgement.

40,000 a month is about 1,800 claims per working day. At 20 pages a claim that is 36,000 pages a day.

## Pilot: 5 officers, 6 weeks
| Week | What happens | Move on when |
|---|---|---|
| 1 | **Shadow.** The copilot works on closed claims. Officers do not see it. | 95% of amounts match what was paid, and every miss is explained |
| 2 to 3 | **Side by side.** Officers decide first, then open the suggestion. | Fewer than 5% of suggestions are wrong in rupees |
| 4 to 5 | **Assisted.** Officers start from the suggestion. Nothing is paid without a person. | Handling time is down by half, and no wrong payment got through |
| 6 | **Decide.** Review overrides with the claims head. | Go, extend or stop |

Officers: two senior, two mid-level, one new joiner, so we learn if it helps or misleads each of them. Start with the Smart and Family plans, then add Senior.

**Rollout after the pilot:** 5 officers, then 25, then one region, then all. Each step needs the numbers of the step before to hold for two weeks. One setting turns the copilot off, and officers go back to the old way with no data lost.

## Success metrics
| Metric | Now | Pilot target |
|---|---|---|
| Received to decision | 4 days | Under 1 day |
| Officer time per claim | Measure in week 1 | Half |
| Suggested amount changed by the officer | none | Under 10%, each with a reason |
| Wrong payments found in a 5% re-check | Measure in week 1 | No higher than today |
| Planted fraud caught | none | 95%, with fewer than 5% false alarms |
| AI cost per claim | none | Under ₹5 |

## Risks
| Risk | What we did | What is left |
|---|---|---|
| AI misreads an amount | A second reading by position on the page. If the lines do not add up, a stronger model reads the bill again. Unconfirmed amounts are marked for the officer | Very poor photos still need a person |
| Officers click Accept without looking | Every number opens its page. Warnings must be cleared with a reason | Send 5% of accepted claims for a second look during the pilot |
| An honest patient is called a fraud | Signals only send a claim to an officer. Letters never mention fraud | Watch false alarms each week |
| Policy wording is unclear | Assumptions are listed in the report | Starr Health to confirm them |
| Azure retires our two AI models on 14 April 2027 | The service adapts to newer models, and three test sets compare a replacement in minutes | Order reserved capacity in South India for GPT-5.4 mini or GPT-5.1 by February. Pay-per-use in India has no successor today |
| Someone outside the team signs up | Invitation only, checked on every request | Move to Starr's own sign-in |
| Quick sign-off becomes automatic habit | Only clean claims up to ₹1,00,000, and 1 in 20 is held back | Compare the held-back claims with the rest each week |
| Core system is slow or down | Retries, and an outbox that never loses or doubles a decision | A long outage delays payment, not decisions |
| A document contains text aimed at the AI | The model fills in a fixed form and cannot set an amount. Page text is treated as data | A forged page can still carry false numbers, which is what fraud checks are for |
| Scope changes | Rules are dated and tested | Shown by the change request |

## Data residency
**Rule: claim documents and what we read from them stay in India.**

| Data | Where it goes | Status |
|---|---|---|
| Pages sent to the AI | Azure OpenAI, **South India, regional Standard** deployments `claims-vision-in` and `claims-gpt4o-in` | In place |
| Page reading by position | On our own server, no outside call | In place |
| Documents, results, audit log | One MongoDB, on the insurer's servers or Indian cloud | In place with the Docker install |
| Officer names and emails for sign-in | Clerk, outside India. No claim data goes there | Replace with Starr's own sign-in for production |

What to know:
- Newer models such as GPT-6 Luna can be ordered from South India, but only with processing across Asia Pacific or worldwide. That breaks the rule above, so we use them only on made-up claims.
- The Azure account already had "Global" deployments. Their resource is in South India, but Microsoft may process Global requests in any country. We did **not** use them, and created two regional ones instead.
- The hosted demo runs on Emergent, and we have not confirmed that its servers are in India. It holds only synthetic claims. Real claims should run on the Docker install inside Starr's network or an Indian cloud region.
- Before go-live: ask Microsoft to switch off human review of prompts for this resource, sign the data processing terms, and agree how long documents are kept. India's DPDP Act and IRDAI's outsourcing rules should be checked by Starr's legal team.
