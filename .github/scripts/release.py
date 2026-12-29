"""Release the Compose-packaged FilmZone Worker to its production targets."""

import json
import os
import re
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID, uuid4


ACCOUNT_ID = "f05d50248c0a88acfb74dcbecaddbc03"
DATABASE_ID = "de4fd8b8-4688-4a5c-8f67-6f3518af5ac6"
WORKER_NAME = "filmzone-production"
DATABASE_NAME = "filmzone-production"
HOST = "https://app.filmzone.ca"
CONFIG = "wrangler.production.jsonc"
MIGRATIONS = Path("migrations")
GAME_TABLE_REBUILD = "20250822013808_add_home_flag.sql"
ACCESS_KEYS = ("CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET")
WORKER_SECRETS = {"FLASK_SECRET_KEY", "HMAC_SECRET_KEY"}
REQUEST_TIMEOUT = 15
SMOKE_TIMEOUT = 90
INITIAL_SMOKE_TIMEOUT = 900
SMOKE_INTERVAL = 5


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


http = build_opener(NoRedirect())


class Cloudflare:
    def __init__(self, token: str) -> None:
        self.headers = {"Authorization": f"Bearer {token}"}
        self.worker = f"/workers/scripts/{WORKER_NAME}"
        self.database = f"/d1/database/{DATABASE_ID}"

    def request(self, path: str, sql: str | None = None) -> dict | list:
        request = Request(
            f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}{path}",
            data=json.dumps({"sql": sql}).encode() if sql is not None else None,
            headers={**self.headers, "Content-Type": "application/json"},
        )
        try:
            with http.open(request, timeout=REQUEST_TIMEOUT) as response:
                payload = json.load(response)
        except HTTPError as error:
            raise RuntimeError(f"Cloudflare API {path} returned HTTP {error.code}.") from None
        if payload.get("success") is not True:
            raise RuntimeError(f"Cloudflare API {path} did not report success.")
        return payload["result"]

    def get_active_version(self) -> str:
        deployments = self.request(f"{self.worker}/deployments")["deployments"]
        if not deployments:
            raise RuntimeError("Production Worker has no deployment to use for recovery.")
        versions = deployments[0]["versions"]
        if len(versions) != 1 or versions[0]["percentage"] != 100:
            raise RuntimeError("The production Worker must have one active version at 100%.")
        return str(UUID(versions[0]["version_id"]))

    def select_query(self, sql: str) -> list[dict]:
        result, = self.request(f"{self.database}/query", sql)
        if result.get("success") is not True:
            raise RuntimeError("Production D1 did not return a successful read.")
        return result["results"]


def verify_config() -> None:
    config = json.loads(Path(CONFIG).read_text(encoding="utf-8"))
    expected_d1 = {
        "binding": "DB",
        "database_id": DATABASE_ID,
        "database_name": DATABASE_NAME,
        "migrations_dir": str(MIGRATIONS),
    }
    if (
        config.get("account_id") != ACCOUNT_ID
        or config.get("name") != WORKER_NAME
        or config.get("d1_databases") != [expected_d1]
        or config.get("workers_dev") is not False
        or config.get("preview_urls") is not False
        or any(key in config for key in ("route", "routes", "env"))
    ):
        raise RuntimeError("Production Wrangler configuration does not match the approved release targets.")


def migration_ledger(cloudflare: Cloudflare) -> tuple[set[str], list[str]]:
    tables = {row["name"].lower() for row in cloudflare.select_query(
        "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT GLOB 'sqlite_*' AND name != '_cf_KV'"
    )}
    if "d1_migrations" in tables:
        return tables, [row["name"] for row in cloudflare.select_query("SELECT name FROM d1_migrations ORDER BY id")]
    return tables, []


def verify_migrations(cloudflare: Cloudflare) -> tuple[list[str], list[str]]:
    packaged = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    if not packaged:
        raise RuntimeError("The release package contains no D1 migrations.")
    tables, applied = migration_ledger(cloudflare)
    if tables - {"d1_migrations"} and not applied:
        raise RuntimeError("Production D1 already contains tables without migration history. Reconcile the ledger first.")
    if applied != packaged[:len(applied)]:
        raise RuntimeError("Production D1 migration history is ahead of or diverges from this commit.")
    pending = packaged[len(applied):]
    # The initial schema history rebuilds Games. It is safe for the empty
    # production bootstrap, including a retry after a partial migration run.
    if GAME_TABLE_REBUILD in pending and "games" in tables and cloudflare.select_query("SELECT 1 FROM Games LIMIT 1"):
        raise RuntimeError("The historical Games rebuild would discard existing rows. Reconcile D1 before release.")
    return packaged, pending


def wrangler(*args: str, output_path: Path | None = None) -> None:
    env = {key: value for key, value in os.environ.items() if key not in ACCESS_KEYS}
    env["CLOUDFLARE_ACCOUNT_ID"] = ACCOUNT_ID
    if output_path is not None:
        env["WRANGLER_OUTPUT_FILE_PATH"] = str(output_path)
    subprocess.run(
        ["uv", "run", "--no-sync", "pywrangler", *args, "--config", CONFIG],
        env=env,
        check=True,
    )


def deploy(commit: str, marker: str) -> str:
    Path(f"public/static/{marker}").write_text(f"{commit}\n", encoding="utf-8")
    with TemporaryDirectory() as directory:
        wrangler_output = Path(directory) / "wrangler.ndjson"
        wrangler("deploy", "--message", f"FilmZone {commit}", output_path=wrangler_output)
        events = [json.loads(line) for line in wrangler_output.read_text(encoding="utf-8").splitlines()]
    deployments = [event for event in events if event.get("type") == "deploy"]
    if len(deployments) != 1 or deployments[0].get("worker_name") != WORKER_NAME:
        raise RuntimeError("Wrangler output did not identify a single production deployment.")
    return str(UUID(deployments[0]["version_id"]))


def smoke_request(path: str, headers: dict[str, str], body: bytes) -> str:
    try:
        with http.open(Request(f"{HOST}{path}", headers=headers), timeout=REQUEST_TIMEOUT) as response:
            if response.status == 200 and response.read(len(body) + 1) == body:
                return "passed"
            return f"HTTP {response.status}, unexpected response"
    except HTTPError as error:
        return f"HTTP {error.code}"
    except (URLError, TimeoutError):
        return "connection failed"


def smoke_test(commit: str, marker: str, access_headers: dict[str, str], initial_route_setup: bool) -> None:
    headers = {**access_headers, "User-Agent": "FilmZone production release", "Cache-Control": "no-cache"}
    timeout = INITIAL_SMOKE_TIMEOUT if initial_route_setup else SMOKE_TIMEOUT
    deadline = time.monotonic() + timeout
    while True:
        health = smoke_request("/actuator/health", headers, b"OK")
        asset = smoke_request(f"/static/{marker}", headers, f"{commit}\n".encode())
        if health == asset == "passed":
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Production smoke failed. Health returned {health}. Release asset returned {asset}.")
        time.sleep(SMOKE_INTERVAL)


def release(summary: dict[str, str]) -> None:
    # verify secret setup and commit details
    commit = os.environ["GITHUB_SHA"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError("The release commit must be a full Git SHA.")
    summary["Commit"] = commit
    required_secrets = ("CLOUDFLARE_API_TOKEN", *ACCESS_KEYS)
    missing = [key for key in required_secrets if not os.environ.get(key)]
    if missing:
        raise RuntimeError(f"Missing GitHub production environment secrets: {', '.join(missing)}.")
    access_headers = dict(zip(("CF-Access-Client-Id", "CF-Access-Client-Secret"),
                              (os.environ[key] for key in ACCESS_KEYS), strict=True))

    verify_config()

    cloudflare = Cloudflare(os.environ["CLOUDFLARE_API_TOKEN"])
    database = cloudflare.request(cloudflare.database)
    if database["uuid"] != DATABASE_ID or database["name"] != DATABASE_NAME:
        raise RuntimeError("Cloudflare D1 metadata does not match the production binding.")

    previous = cloudflare.get_active_version()
    summary["Prior Worker version"] = previous

    secret_names = {entry["name"] for entry in cloudflare.request(f"{cloudflare.worker}/secrets")}
    if not WORKER_SECRETS <= secret_names:
        raise RuntimeError("Production Worker is missing required dashboard secrets.")

    packaged, pending = verify_migrations(cloudflare)
    print(f"Verified {WORKER_NAME} and D1 {DATABASE_NAME} ({DATABASE_ID}). Prior version: {previous}")

    if pending:
        summary["D1 migration status"] = "Started. Check the migration log and ledger if this release fails."
        wrangler("d1", "migrations", "apply", "DB", "--remote", "--force")
        _, applied = migration_ledger(cloudflare)
        if applied != packaged:
            raise RuntimeError("D1 migration ledger does not match the release after migration.")
    summary["D1 migration status"] = f"{len(packaged)} verified in the ledger, {len(pending)} newly applied."

    summary["Worker version"] = "Deploy started. Check the Cloudflare deployment log if this release fails."
    marker = f"filmzone-release-{uuid4().hex}.txt"
    version = deploy(commit, marker)
    summary["Worker version"] = version
    if version == previous or cloudflare.get_active_version() != version:
        raise RuntimeError("Cloudflare did not report the new Worker version at 100% traffic.")

    print(f"Deployed {commit} as Worker version {version}. Starting HTTPS smoke check.")

    initial_route_setup = os.environ.get("INITIAL_ROUTE_SETUP") == "true"
    if initial_route_setup:
        print("The initial release allows up to 15 minutes for the operator to attach the protected Terraform route.")

    summary["Smoke check"] = "Started."
    smoke_test(commit, marker, access_headers, initial_route_setup)
    summary["Smoke check"] = "Passed. HTTPS health and the asset for this release both returned the expected body."


def main() -> None:
    summary = {
        "Commit": "Unavailable",
        "Prior Worker version": "Unverified",
        "D1 migration status": "Not started",
        "Worker version": "Not published by this run",
        "Smoke check": "Not started",
        "Result": "Failed",
    }
    try:
        release(summary)
        summary["Result"] = "Passed"
    except Exception as error:
        if summary["Smoke check"] == "Started.":
            summary["Smoke check"] = "Failed. See the release log."
        raise SystemExit(f"Release failed: {error}") from None
    finally:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write("## Production release\n\n")
            for label, value in summary.items():
                output.write(f"- **{label}** {value}\n")


if __name__ == "__main__":
    main()
