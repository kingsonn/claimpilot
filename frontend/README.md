# Starr Claims workbench

Use the [root installation instructions](../README.md#run-it) for same-origin sign-in. Compose serves the production React bundle and proxies API requests. The frontend uses the relative /api path and an HTTP-only session cookie.

For a reproducible build copy ../deploy/frontend-yarn-v1.txt to yarn.lock, run yarn install --frozen-lockfile and yarn build from this directory. Keep application secrets out of the browser bundle. See the [browser regression check](../docs/EVALUATOR.md).
