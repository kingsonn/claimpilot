#!/bin/sh
# On the pilot host, after mounting the data disk and installing Git, Compose and Caddy.
set -eu
cd /srv/claimpilot/repo
mountpoint -q /srv/claimpilot
test -f .env
test "$(git rev-parse HEAD)" = "$1"
test -z "$(git status --porcelain --untracked-files=normal)"
grep -qx COOKIE_SECURE=true .env
grep -qx "PUBLIC_BASE_URL=https://$2" .env
export COMPOSE_FILE=docker-compose.yml:deploy/volume.yml
export BUILD_COMMIT="$1" COMPOSE_PROJECT_NAME=claimpilot
docker compose config -q
docker compose build
docker compose up -d --wait --wait-timeout 240
docker compose restart web
curl --retry 12 --retry-connrefused --fail --silent 'http://127.0.0.1:8080/api/health/ready?require_workers=true'
curl --fail --silent http://127.0.0.1:8080/api/version | grep -F "$BUILD_COMMIT"
