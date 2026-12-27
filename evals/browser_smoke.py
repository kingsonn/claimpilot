"""Smoke-test a disposable Compose project with local images and no cloud credentials."""
import os
from pathlib import Path
import tempfile
import secrets
import subprocess

from playwright.sync_api import expect, sync_playwright


def exercise(compose, port):
    origin = f"http://localhost:{port}"
    password = secrets.token_urlsafe(24)
    setup = """
import asyncio, os, sys
from copilot.access import bootstrap, create_account, SecretStr
assert os.environ["DB_NAME"] == "browser_ci"
async def setup():
    password = sys.stdin.read()
    await bootstrap("admin@example.invalid", SecretStr(password))
    await create_account("officer@example.invalid", "officer", password)
asyncio.get_event_loop().run_until_complete(setup())
"""
    subprocess.run([*compose, "exec", "-T", "api", "python", "-c", setup],
                   input=password, text=True, check=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for role in ("admin", "officer"):
            page = browser.new_page(base_url=origin)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto("/sign-in")
            page.get_by_label("Work email").fill(role + "@example.invalid")
            page.get_by_label("Password", exact=True).fill(password)
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_test_id("queue-empty")).to_be_visible()
            page.reload()
            expect(page.get_by_test_id("user-role")).to_contain_text("Admin" if role == "admin" else "Claims officer")
            team = page.get_by_test_id("nav-team")
            if role == "admin":
                team.click()
                expect(page.get_by_test_id("invite-form")).to_be_visible()
            else:
                expect(team).to_have_count(0)
                assert page.request.get("/api/users").status == 403
            page.get_by_test_id("nav-what-if").click()
            expect(page.get_by_text("What if the policy changed?", exact=True)).to_be_visible()
            page.get_by_test_id("nav-handwriting").click()
            expect(page.get_by_text("Handwriting check", exact=True)).to_be_visible()
            page.get_by_role("button", name="Sign out").click()
            expect(page.get_by_label("Work email")).to_be_visible()
            assert page.request.get("/api/claims").status == 401
            assert not errors, errors
            page.close()
            print(role, "passed")
        browser.close()


def main():
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    # Each invocation owns a fresh project and volume. Ignore the operator's runtime .env.
    project = "cpbrowser" + secrets.token_hex(6)
    port = 18081
    with tempfile.TemporaryDirectory() as tmp:
        override = Path(tmp) / "browser.yml"
        override.write_text("""services:
  api:
    image: ${TEST_API_IMAGE:-claimpilot-api}
  worker:
    image: ${TEST_API_IMAGE:-claimpilot-api}
  web:
    image: ${TEST_WEB_IMAGE:-claimpilot-web}
    ports: !override ["127.0.0.1:18081:80"]
""", encoding="utf-8")
        for key in (root / "deploy/env.example").read_text(encoding="utf-8").splitlines():
            if "=" in key and not key.startswith("#"):
                os.environ.pop(key.split("=")[0], None)
        os.environ.update(DB_NAME="browser_ci", CORS_ORIGINS=f"http://localhost:{port}",
                          PUBLIC_BASE_URL=f"http://localhost:{port}", COOKIE_SECURE="false",
                          EVAL_HOOK_ENABLED="false", COMPOSE_PROFILES="")
        compose = ["docker", "compose", "--env-file", "deploy/env.example", "-p", project,
                   "-f", "docker-compose.yml", "-f", str(override)]
        try:
            subprocess.run([*compose, "up", "--no-build", "--wait", "--wait-timeout", "150"], check=True)
            exercise(compose, port)
        finally:
            subprocess.run([*compose, "down", "--volumes"], check=True)


if __name__ == "__main__":
    main()
