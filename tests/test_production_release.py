import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

import release

# uses fake Cloudflare responses and mocks the Wrangler command so the tests can check failure behavior of our release script
@pytest.fixture
def packaged_migrations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    migrations = ["20250604014010_create_users.sql", release.GAME_TABLE_REBUILD]
    for name in migrations:
        (tmp_path / name).touch()
    monkeypatch.setattr(release, "MIGRATIONS", tmp_path)
    return migrations


@pytest.fixture
def cloudflare() -> Mock:
    client = release.Cloudflare("test-secret")
    return Mock(spec_set=client, database=client.database, worker=client.worker)


def test_empty_d1_can_bootstrap(packaged_migrations: list[str], cloudflare: Mock) -> None:
    cloudflare.select_query.return_value = []
    packaged, pending = release.verify_migrations(cloudflare)
    assert packaged == pending == packaged_migrations
    assert "'_cf_KV'" in cloudflare.select_query.call_args.args[0]


def test_untracked_schema_blocks_migration(packaged_migrations: list[str], cloudflare: Mock) -> None:
    cloudflare.select_query.return_value = [{"name": "Games"}]
    with pytest.raises(RuntimeError, match="without migration history"):
        release.verify_migrations(cloudflare)


def test_game_rebuild_blocks_if_game_rows_exist(packaged_migrations: list[str], cloudflare: Mock) -> None:
    cloudflare.select_query.side_effect = [
        [{"name": "Games"}, {"name": "d1_migrations"}],
        [{"name": packaged_migrations[0]}],
        [{"1": 1}],
    ]
    with pytest.raises(RuntimeError, match="discard existing rows"):
        release.verify_migrations(cloudflare)


def test_divergent_ledger_blocks_migration(packaged_migrations: list[str], cloudflare: Mock) -> None:
    cloudflare.select_query.side_effect = [
        [{"name": "d1_migrations"}],
        [{"name": packaged_migrations[-1]}],
    ]
    with pytest.raises(RuntimeError, match="diverges"):
        release.verify_migrations(cloudflare)


def test_deploy_reads_version_from_wrangler_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commit = "a" * 40
    marker = "filmzone-release-test.txt"
    version = "7621aee9-5d3f-4cc9-8dc3-0448776aa392"
    static = tmp_path / "public" / "static"
    static.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    def fake_wrangler(*args: str, output_path: Path) -> None:
        assert args == ("deploy", "--message", f"FilmZone {commit}")
        assert (static / marker).read_text(encoding="utf-8") == f"{commit}\n"
        event = {"type": "deploy", "worker_name": release.WORKER_NAME, "version_id": version}
        output_path.write_text(f"{json.dumps(event)}\n", encoding="utf-8")

    monkeypatch.setattr(release, "wrangler", fake_wrangler)
    assert release.deploy(commit, marker) == version


@pytest.mark.parametrize("failed_check", ["verify_config", "wrangler", "smoke_test"])
def test_release_stops_at_failed_check(
    failed_check: str, monkeypatch: pytest.MonkeyPatch, packaged_migrations: list[str], cloudflare: Mock,
) -> None:
    commit = "a" * 40
    prior_version = "9497a92f-07c0-41f8-a593-66bdd3789aad"
    new_version = "7621aee9-5d3f-4cc9-8dc3-0448776aa392"
    monkeypatch.setenv("GITHUB_SHA", commit)
    for key in ("CLOUDFLARE_API_TOKEN", *release.ACCESS_KEYS):
        monkeypatch.setenv(key, "test-secret")
    cloudflare.request.side_effect = [
        {"uuid": release.DATABASE_ID, "name": release.DATABASE_NAME},
        [{"name": name} for name in release.WORKER_SECRETS],
    ]
    cloudflare.get_active_version.side_effect = [prior_version, new_version]
    monkeypatch.setattr(release, "Cloudflare", Mock(return_value=cloudflare))
    monkeypatch.setattr(release, "verify_config", Mock())
    monkeypatch.setattr(release, "verify_migrations", Mock(return_value=(packaged_migrations, packaged_migrations)))
    monkeypatch.setattr(release, "migration_ledger", Mock(return_value=({"d1_migrations"}, packaged_migrations)))
    monkeypatch.setattr(release, "wrangler", Mock())
    monkeypatch.setattr(release, "deploy", Mock(return_value=new_version))
    monkeypatch.setattr(release, "smoke_test", Mock())
    error = subprocess.CalledProcessError(1, "wrangler") if failed_check == "wrangler" else RuntimeError("failed check")
    getattr(release, failed_check).side_effect = error
    summary = {}
    with pytest.raises(type(error)) as raised:
        release.release(summary)
    assert raised.value is error
    if failed_check == "smoke_test":
        assert summary["Prior Worker version"] == prior_version
        assert summary["Worker version"] == new_version
    else:
        release.deploy.assert_not_called()
    if failed_check == "verify_config":
        release.wrangler.assert_not_called()
