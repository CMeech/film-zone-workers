# FilmZone

FilmZone is a volleyball film and statistics application for coaches and players.

Start the local Worker and open [FilmZone](http://localhost:8787).

```sh
docker compose up --build
```

Compose applies local D1 migrations and seeds synthetic D1 and R2 data on first startup. The default coach is `browser-coach` with password `coach-pass`. The player access code is `player-access`.

Run the regression suite in a disposable Compose project.

```sh
sh tests/integration/run.sh
```

See [Development](docs/development.md) for migration, seeding, reset, and individual test commands.
