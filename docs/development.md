# FilmZone development workflow

Run application tooling through Docker Compose. A fresh checkout runs locally
without Cloudflare credentials or Redis.

## Start the Worker

```sh
docker compose up --build
```

Open [FilmZone](http://localhost:8787). Set `FILMZONE_PORT` before startup to
override the host port. Use `localhost` so the browser sends the development
session cookie. Compose builds the browser assets inside the image.

The startup services apply pending D1 migrations in order and initialize the
synthetic dataset in local D1 and R2 on first startup. A named Compose volume
preserves both stores and the seed marker across restarts and rebuilds. Logs
from `docker compose logs migrate seed worker` show setup and Worker errors.

| Role | Username | Password or access code |
| --- | --- | --- |
| Admin | `browser-admin` | `admin-pass` |
| Coach | `browser-coach` | `coach-pass` |
| Player | | `player-access` |

## Migrate and seed separately

Stop the Worker before explicitly running setup against the development volume.

```sh
docker compose stop worker
docker compose run --rm --build --no-deps migrate
docker compose run --rm --no-deps seed
docker compose up -d --wait worker
```

The seed command skips a previously initialized volume. To discard local
changes and restore the initial fixtures, reset the development volume.

```sh
docker compose down --volumes
docker compose up --build
```

Only run that reset for the local development project whose data you intend to
discard. Offline SQLite backup import and VPS recovery use separate tooling and
the historical migrations. Keep backups outside the development volume.

## Run tests

```sh
sh tests/integration/run.sh              # all suites
sh tests/integration/run.sh unit         # pytest without Wrangler
sh tests/integration/run.sh integration  # pytest with local D1 and R2
sh tests/integration/run.sh browser      # Chromium at 390x844 and 1440x900
```

The runner uses a fresh Compose project with isolated storage and removes that
project on exit. Both integration and Playwright use migrations and synthetic
fixtures in the disposable D1 and R2 bindings of the test Worker. CI runs the
same command.

## Frontend assets

`static/css/tailwind.css` and `static/js/**` are generated. Edit
`assets/css/input.css` and `assets/js/**`, then rebuild with
`docker compose up --build`. The Worker image runs the Tailwind and esbuild
tooling and serves the resulting files. Treat `resources/` and `stats-data/`
as legacy runtime data.
