# Testing officer access

Use the [current setup](README.md#run-it) and a disposable database. Bootstrap the first administrator privately, then invite an officer from Team. Never publish credentials. For the automated browser test see the [evaluator guide](docs/EVALUATOR.md).

Verify both roles can open the queue and inspect evidence. Only the administrator should see Team and Audit log. Verify the officer receives HTTP 403 from the user list. After logout the claims API must return 401. Password reset and disabling access invalidate existing sessions. Run the MongoDB-backed tests in tests/test_local_auth.py.

The evaluation hook has its own enable flag and requires no browser session.
