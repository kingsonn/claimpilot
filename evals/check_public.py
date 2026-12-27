"""Anonymous health and contract preflight. Never enqueue a claim or perform inference."""
import argparse
from urllib.parse import urlsplit

import httpx


def check(http, expected_commit=None):
    def expect(method, path, expected):
        response = http.request(method, path, **({"json": {}} if method == "POST" else {}))
        if response.status_code != expected:
            raise ValueError(f"{method} {path} returned {response.status_code}, expected {expected}")
        return response

    for path in ("/", "/sign-in"):
        if "text/html" not in expect("GET", path, 200).headers.get("content-type", ""):
            raise ValueError(f"Missing web application at {path}")
    version = expect("GET", "/api/version", 200).json()["commit"]
    if not version or version == "unknown" or (expected_commit and version != expected_commit):
        raise ValueError("Missing or unexpected build commit")
    health = expect("GET", "/api/health/ready?require_workers=true", 200).json()
    if health["database"] != "ok" or health["workers_alive"] < 1 or not health["can_process_new_claims"]:
        raise ValueError("Database or workers unavailable")
    expect("GET", "/api/claims", 401)
    # FastAPI can reject invalid JSON before checking the environment flag.
    # The public fixture independently exercises the same enablement check.
    pdf = expect("GET", "/api/eval/fixtures/change_request_cases/CR-02/scan_01.pdf", 200)
    if not pdf.content.startswith(b"%PDF-"):
        raise ValueError("The fixture was not a PDF")
    expect("POST", "/api/eval/claims", 422)
    expect("GET", "/api/eval/claims/preflight-missing-id", 404)
    return {"commit": version, "workers": health["workers_alive"], "queue": health["queue"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--commit")
    args = parser.parse_args()
    origin = urlsplit(args.base)
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.path.strip("/") or origin.query or origin.fragment:
        parser.error("--base must be an HTTPS origin")
    with httpx.Client(base_url=args.base, timeout=20) as http:
        print(check(http, args.commit))
