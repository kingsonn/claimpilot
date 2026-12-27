# How to evaluate ClaimPilot

[Open the pilot](https://claimpilot-starr-in.centralindia.cloudapp.azure.com) · [Running version](https://claimpilot-starr-in.centralindia.cloudapp.azure.com/api/version) · [Worker readiness](https://claimpilot-starr-in.centralindia.cloudapp.azure.com/api/health/ready?require_workers=true) · [Measured results](EVALUATION.md)

## Automated evaluation

Use an HTTP client without credentials. The officer sign-in screen protects the workbench. The evaluation routes use EVAL_HOOK_ENABLED=true. Send synthetic files only. A valid submission incurs inference charges and becomes part of the evaluator's persistent history.

For a check without inference, install the Python dependencies in deploy/requirements.txt and run from the repository root.

~~~sh
python evals/check_public.py --base https://claimpilot-starr-in.centralindia.cloudapp.azure.com
~~~

This checks the HTML pages, build, database, workers, protected queue, public PDF, request validation and unknown status ID. It cannot establish extraction accuracy. The optional --commit argument requires an exact deployed SHA. An evidence-only repository update can be newer than the running image.

### Submit and poll

POST JSON to [the evaluation endpoint](https://claimpilot-starr-in.centralindia.cloudapp.azure.com/api/eval/claims). Replace the example file URL and policy number with a publicly downloadable synthetic document and its sandbox policy. Use a JSON boolean for network. False means outside the network.

~~~json
{"claim_id":"EXAMPLE-001","policy_number":"POLICY_NUMBER","files":["https://example.org/synthetic.pdf"],"network":false}
~~~

The only acknowledgement key is status_url. GET that absolute HTTPS URL every three seconds until ready or failed. Keep the URL private. Processing is asynchronous. Allow extra time when the queue is busy. The following shows the shape of a ready response with illustrative values.

~~~json
{
  "status": "ready",
  "result": {
    "decision": "partial",
    "payable_amount": 35000,
    "claim_type": "inpatient",
    "fields": {
      "patient_name": "Example Patient",
      "admission_date": "2027-01-12",
      "discharge_date": "2027-01-16",
      "diagnosis": "Pneumonia",
      "total_billed": 50000
    },
    "fraud_flags": []
  }
}
~~~

- M7 adds claim_type with inpatient or daycare. The four public flags are duplicate_bill, impossible_dates, total_mismatch and name_age_mismatch.
- For a planted duplicate use distinct claim IDs, wait for the first result and then send the second to the same deployment. Reusing the same ID denotes resubmission. Demo and desk records have separate histories.
- If the server returns 429, wait before sending again. Never repeat a successful POST just to poll. The pilot permits five submissions per minute with a burst of 45.
- The [approval label assumption](RULE_ASSUMPTIONS.md) is configurable and audited. A 95% threshold reproduced 20 of 20 supplied decisions. Requiring full payment reproduced 14 of 20. Neither changed rupee amounts.

### Reproduce the tests

Run the [offline gates](../README.md#run-it) first. For fresh AI tests use an **isolated instance with an empty database**. Pass its HTTPS origin as BASE. Ensure the hook is enabled and PUBLIC_BASE_URL matches that origin. Use separate databases for independent runs. Keep linked duplicate pairs together.

~~~sh
python evals/e2e_hook.py --base "$BASE" --set change --sequential --strict --tag isolated
python evals/e2e_hook.py --base "$BASE" --set gold --strict --tag isolated
python evals/e2e_hook.py --base "$BASE" --set latency --sequential --strict --tag isolated
~~~

The first example tests serial submission. Omit --sequential for the concurrent benchmark. Additional sets are blind_cases and blind_cases_2 through blind_cases_5. Strict mode checks the origin and shape of status URLs, stable final responses and expected fields. Timing-only cases have no correctness labels. The JSON reports under evals/reports include queue time, processing stages and model cost when available. False approval rate uses completed claims whose expected decision was not approve. Field micro F1 counts a wrong value as a missed target and an incorrect prediction. Timeouts contribute missed targets.

## Manual review

Use a privately provisioned officer account. Never post an administrator password. Follow the [seven-minute walkthrough](WALKTHROUGH.md). Open CR-04, trace a deduction, inspect the cited text and compare the network settings in What-if. Leave the pilot records unchanged. Use an isolated sandbox for decision submission.

For the repeatable local UI regression, install Chrome, Python Playwright 1.51.0 and Docker Compose supporting !override. Build the two application images, then run the script. It uses a disposable database, temporary credentials and loopback port 18081. It removes its own Compose volume on exit.

~~~sh
docker compose -p claimpilot build api web
python evals/browser_smoke.py
~~~

To check genuine handwriting, use a pen-written fictional record with a separately transcribed reference. Enter the reference before reading, then inspect missed fields and text accuracy. Keep this measurement separate from generated handwriting fonts and Unicode comparison tests.
