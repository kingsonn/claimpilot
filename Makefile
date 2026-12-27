.PHONY: test rules m7 evals holdout fraud gates blind hook durability docker health

test:        ## every unit, contract and mocked test
	pytest -q
rules:
	pytest -q tests/test_rules.py tests/test_hardening.py -k "not hook"
m7:
	pytest -q tests/test_rules.py tests/test_hardening.py -k "day_care or rules_version or copay or 2027 or admission"
evals:       ## cached regression: gold 20, change 16, pack 60, baseline gate, blind replay
	python evals/run_evals.py --check && python evals/gates.py && python evals/replay_blind.py
holdout:
	python evals/holdout_rules.py --check
fraud:
	python evals/fraud_cases.py --check && pytest -q tests/test_fraud.py
approval:
	python evals/approval_threshold.py
hook:        ## make hook BASE=https://your-host SET=change
	python evals/e2e_hook.py --base $(BASE) --set $(or $(SET),change)
fresh:       ## read the client pack again with Azure (costs money)
	python evals/extract_pack.py
durability:
	python evals/durability.py
docker:
	cp -n deploy/env.example .env; docker compose config -q && docker compose up -d --build && docker compose ps
health:
	curl -fs $(or $(BASE),http://localhost:8080)/api/health/ready
