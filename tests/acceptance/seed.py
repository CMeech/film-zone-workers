"""Emit deterministic fixture SQL for Wrangler's disposable local bindings."""

from hmac import digest
from os import environ
from pathlib import Path


fixture_sql = Path(__file__).with_name("fixture.sql").read_text()
for password in ("admin-pass", "coach-pass", "away-coach-pass", "player-access", "away-player-access"):
    hashed = digest(environ["HMAC_SECRET_KEY"].encode(), password.encode(), "sha256").hex()
    fixture_sql = fixture_sql.replace(f"<{password}>", hashed)
print(fixture_sql)
