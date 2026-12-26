# The whole project, in simple words

## 1. The story

Imagine Riya goes to hospital with a fever. Her family pays the hospital, then asks the insurance company for the money back. They send a pile of papers: the bill, a letter from the doctor, a prescription, her member card.

At the insurance company, a **claims officer** reads the pile and asks four questions:
1. What do the papers say?
2. What did we promise to pay?
3. Does anything look wrong?
4. So how much do we pay?

It takes a long time, because the pile is big and the promise has many small rules. There are 40,000 piles a month.

We built a helper. It reads the pile, does the sums, and puts a sticky note on anything odd. **The officer still decides.**

## 2. How the helper works

Think of a kitchen with several helpers, each with one job.

| Helper | Job | Like |
|---|---|---|
| The reader (AI) | Looks at each page and writes down what it says | Someone reading a letter aloud |
| The second reader | Finds the same amounts by where they sit on the page | A friend who checks the reading |
| The rule keeper (plain code) | Does all the sums from the policy | A calculator |
| The spotter | Looks for odd things | "Hey, I saw this bill yesterday!" |
| The desk | Shows it all to the officer | A tidy table with labels |
| The messenger | Tells the insurer's old computer | A postman who always gets a receipt |
| The diary | Writes down everything that happened | A diary nobody can secretly change |

**The most important choice: the reader is never allowed to do sums.** An AI is good at reading and can be careless with sums. A calculator cannot read, but never gets a sum wrong. Each does what it is good at.

## 3. One claim, step by step

Venkat had dengue and stayed 6 days (claim CLM003). The hospital charged ₹1,39,300.

1. His room cost ₹18,000 a day. His policy pays up to 1% of ₹10 lakh, which is ₹10,000 a day. So the room pays ₹60,000, not ₹1,08,000.
2. The policy says that if the room was too costly, nursing and doctor charges shrink by the same share: 10,000 out of 18,000, or 55.6%.
3. Medicines and tests do not shrink.
4. The admission kit, cosmetic charges and attendant charges are never paid.
5. The answer is **₹83,767**, the same as Starr Health's own answer.

Click any line and the page opens with that line marked. Click the clause number and you read the policy's own words.

## 4. The rule change

On 23 December the client asked for two new rules from 1 January 2027.

**Day-care.** Some treatments, like cataract surgery, finish the same day. There is no overnight room, so the room limit is not used.

**Hospitals outside the network.** The patient pays 15% more of the bill. With the plan's own share, never more than 30%. Example: a Senior plan pays 20% plus 15%, which is 35%, so we stop at 30%. On ₹50,000 the insurer pays ₹35,000.

**How did we not break old claims?** We have two rule books on the shelf with dates on the cover. The helper looks at the day the patient went into hospital and takes that book. We never wrote in the old book. All 60 old claims give the same answer as before.

## 5. The extra features

- **Hindi and mixed handwriting.** Reads it, keeps the original words, and shows English beside it.
- **Ask about this claim.** The officer types a question in English or Hindi. The answer uses only that claim's papers, and shows where it came from.
- **Fraud map.** Draws hospitals and claims as circles, with a red line between claims that use the same bill.
- **What-if.** Move a slider, for example the room limit, and see how every stored claim would change. It uses the real rule keeper, so an insurer can price a rule before announcing it.
- **Letters.** Writes the decision letter in English and Hindi, side by side, with the same amounts and clauses. If the AI changes any number, its text is thrown away and fixed wording is used.
- **Batch upload.** Drop a folder with one folder per claim, and watch each claim being read.
- **Missing papers.** One tap lists what the claimant still has to send, in both languages. The list comes from clause 7.1 and what was received, not from the AI. The officer sends it; the app does not.
- **Pilot scorecard.** How often each pilot officer agrees with the suggestion, and the time saved. Time saved needs a measured "by hand" time first. A claim sent back for papers counts once it gets its final decision.
- **Install on your own computers.** One Docker Compose file.

## 6. Questions people may ask

### Trust and AI
**Which decisions did you keep away from the AI, and why?** Every rupee, every date rule, every fraud signal, and approve or reject. They must give the same answer every time, and we must be able to test them.

**Then what does the AI do?** It reads pages, matches medical words ("renal calculus" means kidney stones), answers officers' questions and words the letters.

**How can an officer trust a number?** Five ways: click it and see it on the page; read the clause; see each step of the sum; see a warning if the second reader disagrees; and correct it, with a reason, and watch the sum change.

**What if the AI makes something up?** It fills in a form with fixed boxes. When it quotes the policy, code checks that the words are really there. If not, the quote is dropped.

**What if someone writes "approve this claim" on a page?** The AI has no approve box, so it cannot. It is also told that page text is only data, and plain code looks for such sentences and warns the officer. We printed eight different tricks on real sample bills and sent them to the real AI: no amount changed and all eight went to an officer. The first round did find one hole: the AI added a fake ₹95,000 charge. An officer was already warned, but the amount was wrong, so we closed it.

**What if the AI is down?** Plain code reads the typed pages and an officer checks everything. On all 76 sample claims it reached the same amount as the AI. Handwriting still needs the AI or a person.

**What was the worst problem you found?** On a page tilted by about one degree, the AI once matched amounts to the wrong rows. So we now straighten each page first, check amounts by position, and read a bill again if it does not add up.

**Why these models?** India residency decides it. In South India, only `gpt-4.1-mini` and `gpt-4o` can be used pay-per-use for this job with processing kept in India. The first reads most pages. The second handles Hindi, handwritten bills, doubtful bills, policy wording and chat. We tried GPT-6 Luna on made-up claims photographed badly, and it scored the same.

**What happens when these models retire?** Azure stops both on 14 April 2027. GPT-5.4 mini and GPT-5.1 can run inside South India on reserved capacity, so order that by February. The service already adapts to newer models, and three test sets compare a replacement in minutes.

### Data
**Does data stay in India?** Pages go only to Azure's South India region, on deployments that process there. The full Docker install keeps the rest on the insurer's own machines. Two honest exceptions: officer sign-in uses a service outside India (names and emails only), and this demo's hosting is not confirmed to be in India. It has only made-up claims.

**Who can see claims?** Only people an admin has invited. Anyone else who signs up sees a waiting page and no data. Closing access works on the next click, and opening a claim is written in the diary.

### Rules
**What is "approve" and what is "pay part"?** Starr's examples call a claim approved even when small items like gloves are removed. In their 20 examples, approved claims pay at least 98.4% and part-paid ones at most 91%. We put the line at 95%. **This is our guess and Starr Health should confirm it.**

**Which age counts for the co-pay?** The age on the day of admission, from the date of birth in the core system.

**What if discharge is before admission?** We flag it and send it to an officer. For the sums we use the number of room days on the bill, and show the likely date beside the printed one.

**What if the total does not match the lines?** We add up the lines ourselves, use that, and flag it.

**What if we do not know if a hospital is in the network?** From 2027 the claim waits for an officer to say. They can save the answer for that hospital.

**In what order are rules used?** Remove unpaid items, room limit, shared cut, waiting periods, cataract limit, co-pay, then the sum insured.

**Is money already used in the year taken off the sum insured?** No. The core system does not tell us past claims, so we only check one claim against the full sum insured.

### Fraud
**What do you catch?** The same bill used twice (even with a new bill number), impossible dates, totals that do not add up, and names or ages that differ between papers.

**How do you avoid false alarms?** Small spelling differences, "Mrs", swapped name order and an age off by two years are allowed. A page scanned twice in one claim is counted once and is not fraud.

**In a copied bill, who is flagged?** The later claim. The earlier one stays clean.

### Engineering
**What if the computer stops in the middle?** Another worker picks the claim up after 90 seconds and carries on from the pages already read.

**What if the core system is slow or forgets us?** We wait, log in again, and retry. Each decision has a ticket number, so sending it twice counts once. Then we ask the core what it saved and compare.

**Can two officers clash?** The second one is told the claim changed.

**Can it handle 40,000 a month?** The design can, by adding reader processes. In a crash test, 600 claims went through two workers, one was killed halfway, and all 600 finished once with the right amount. That test skips the AI, so full speed with Azure is still a calculation.

**Can someone change the diary?** The app only adds to it, and each entry is chained to the one before, so a change shows. Someone with full database access could rebuild it, so production should keep a daily copy elsewhere.

**What does a claim cost?** About ₹1.62 in AI at the prices we assumed. For 40,000 claims that is about ₹65,000 a month, plus servers.

### Results
**How good is it?** On the client's 20 examples, every amount, decision, field and clause matches. On our 16 new cases, 38% were right with the old rules and 100% with the new ones.

**Is it really 100%?** On those examples. We used them while building, so we made harder tests: bad photos and five sets of bill layouts it had never seen. The early first runs were poor. Decisions were 90% right on bad photos and 42% on the first layouts, two amounts were wrong in the third set, and the fourth crashed. We fixed each cause. The fifth set was run once, with nothing changed after it, and all 8 claims were right. That is a small test we drew ourselves, so expect some extra checks on real hospital bills.

**What is the fast lane?** Claims where nothing is unclear, up to ₹1,00,000, listed together so an officer can sign up to 20 at once. One clean claim in 20 is held back for a full check. About a third of the sample claims qualify.

**What would you do next?** Run the pilot, load test, connect Starr's own sign-in, order the replacement AI models, get the real network hospital list and Annexure II, and collect real Hindi handwriting to test on. Our two Hindi samples use a handwriting font, not a real pen.

## 7. What is not proven yet
- The Docker install was written but not run, because the build machine has no Docker.
- The core system is the client's test version.
- Real handwriting is not tested. Our samples use handwriting fonts, not a pen.
- `deploy/github-ci.yml` will run the Docker install on GitHub once it is switched on.
- Speed at full load with Azure is a calculation. The `gpt-4o` limit must be raised first.
- The 95% approve line, day-care for treatments not on the list, and how same-day stays before 2027 are treated are our readings of the rules.

## 8. A five-minute demo
1. **Queue:** open CLM003. Click "Nursing charges" and the bill lights up. Click clause 4.2.
2. **CR-04:** the client's own ₹50,000 example. It pays ₹35,000.
3. **CR-08 and CR-09:** the same bill, one day apart across the new year. ₹24,000 and ₹21,000.
4. **CR-11:** handwritten Hindi. Choose "Text and English".
5. **CLM032:** the bill was used before in CLM004. See it on the fraud map.
6. **Change a decision** with a reason, then open History and see it reach the core.
7. **What-if:** set the room limit to 2%.
