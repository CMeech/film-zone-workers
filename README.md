# film-zone
Application code for Volleyball film tracking software

## Local Workers quick start

From the checkout root, start or rebuild the Worker at `http://localhost:8787`.
Startup applies local D1 migrations and seeds disposable D1 and R2 fixtures.

```sh
export COMPOSE_FILE=docker-compose.workers-spike.yml
docker compose up --build -d worker
```

To reseed the fixtures in the same shell:

```sh
docker compose stop worker
docker compose run --rm --no-deps seed
docker compose up --build -d worker
```

**Destructive reset for disposable local state only.** These commands delete
the Workers binding volume and recreate it with fresh fixtures.

```sh
docker compose down --volumes
docker compose up --build -d worker
```

Run `unset COMPOSE_FILE` before switching back to the default Compose workflow.

## Local Worker acceptance

Run `tests/acceptance/run.sh` from the checkout root to run pytest and Chromium
through Docker Compose. The runner uses port 8789 by default
(`FILMZONE_ACCEPTANCE_PORT` overrides it), starts with fresh D1 and R2 state,
checks persistence across a Worker restart, and removes the test stack on exit.
