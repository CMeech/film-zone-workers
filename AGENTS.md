# FilmZone contributor guide

FilmZone is a server-rendered Flask application for coaching high-school boys volleyball. Keep changes small and feature-oriented, and preserve the authorization and active-team boundaries on every request.

## Read first

- See `docs/architecture.md` for the repository map, request lifecycle, data model, deployment details, and known risks.
- See `docs/development.md` before running the application, project tooling, or asset builds.
- See `docs/verification.md` before testing a change or recording verification evidence.
- The working tree may contain local database, upload, generated asset, IDE, or Docker changes. Do not modify, delete, or commit them unless the task explicitly includes them.
- `static/css/tailwind.css` and `static/js/**` are generated outputs. Edit `assets/css/input.css` and `assets/js/**`, then rebuild.

## Plane task requirements

Record task-specific implementation notes, one-off instructions, rationale, and verification evidence in the Plane ticket. Do not add Markdown files for these details. Keep essential project-wide instructions concise in the existing root README.

- Every Plane task must have a **Requirements** section written in EARS (Easy Approach to Requirements Syntax). Apply this when creating or refining a task, and check it before implementing an existing task.
- Write one observable, verifiable requirement per statement. Use the EARS pattern that fits: “The system shall …” for always-applicable behavior, “When …, the system shall …” for an event, “While …, the system shall …” for a state, “Where …, the system shall …” for an optional feature, or “If …, then the system shall …” for unwanted behavior. Name the actual system, actor, or deliverable as appropriate, including for documentation, research, and operational tasks.
- Cover applicable error cases, permissions, and compatibility constraints. Example: “When an authenticated coach requests the roster for their active team, FilmZone shall return only that team’s players.”
- If an existing task lacks EARS requirements, draft them from the agreed scope before implementation. Resolve unclear or conflicting behavior with the task owner before implementing the affected work.

## Application conventions

- Before committing, add type hints to new or changed Python function arguments, give helpers descriptive names, name non-obvious conditions and numeric constants, and briefly explain why tricky library calls or workarounds are needed.
- The Worker entry point is `src/worker.py`. The Flask app factory is `libs.init.init_app.create_app()`.
- Add a feature under `features/<feature>/`, normally separating its blueprint (`*_view.py`), repository (`*_repository.py`), and plain model object.
- Register new blueprints in `features/register_views.py` and use a feature URL prefix.
- Views render Jinja templates or return JSON. Templates live under `templates/<feature>/`; browser code lives under `assets/js/components/<feature>/`.
- Repositories own SQL. Use parameterized queries and the D1 helpers in `features/db/db.py`. Use a D1 batch for atomic multi-statement writes.
- Schema changes require a new timestamped SQL migration under `db/migrations/`. Preserve historical migration files and their dbmate markers.
- Game stat JSON must remain compatible with `schemas/game_schema.json`.

## Authentication and tenant isolation

- `@require_auth` must be the outer authorization prerequisite. It resolves the session token into the request-local profile.
- Add `@pre_authorize([...])` for role-restricted operations. Existing privileged write roles are usually `Role.ADMIN` and `Role.COACH`.
- Add `@team_required` to every team-scoped route. It validates the `activeTeamId` cookie against the authenticated user's team IDs and puts the ID in Flask `g`.
- Decorator order is significant. Follow existing routes: `@route`, `@require_auth`, optional `@pre_authorize`, then `@team_required` (some older routes vary; preserve behavior unless the task is specifically an auth refactor).
- Never trust a team ID, user ID, game ID, event ID, or resource ID just because it came from the browser. Fetch the record and verify it belongs to `get_active_team_id()` before reading, changing, or deleting it.
- Coach login uses a username and password, and player login uses a shared access code. Both create an opaque D1 session token and put that token in the signed Flask session cookie.
- State-changing browser requests must include the CSRF token from `<meta name="csrf-token">` as `X-CSRFToken` (or submit a protected form).

## D1 query cost

- **D1 is the only application database in development, CI, and production.** SQLite is reserved for offline legacy backup imports and independent VPS recovery. Usage counts rows scanned, including rows the query discards. Prioritize read savings on frequent queries.
- Reuse existing keys and add only targeted indexes through new migrations. Keep team filters in parameterized SQL.
- For hot queries, inform the developer to compare `EXPLAIN QUERY PLAN` and staging D1 `meta.rows_read` before and after. Verify that unrelated teams do not inflate team-scoped reads.

## Concurrency and state

- Production can serve requests concurrently. Do not put request or user state in module globals. Flask `g` is request-local and is the established location for profile/team context.
- Keep D1 write batches short. Authentication sessions are shared through D1 across Worker instances.
- File upload and database changes are separate operations today. For new work, handle partial failure and avoid filename collisions within a team.
- Game tracking autosaves a whole JSON document after a debounce. Concurrent editors currently have last-write-wins behavior; do not imply stronger guarantees without adding versioning or locking.

## Frontend and CSP

- UI is SSR Jinja plus Alpine's CSP build. Alpine component expressions must be CSP-compatible; register component behavior in JavaScript rather than adding complex inline expressions.
- The per-request CSP nonce is available as `g.csp_nonce`. Any template script/style tag that needs a nonce should follow the base template pattern.
- GSAP and RxJS are bundled through esbuild. Tailwind 4 and daisyUI scan `assets/` and `templates/` through `assets/css/input.css`.
- Preserve `credentials: 'same-origin'` and the CSRF header on authenticated fetch calls.

## Development and verification invariants

This project is run and verified exclusively through Docker Compose. Do not
invoke Flask, Python, pytest, npm, dbmate, or other project tooling directly on
the host machine, and do not assume those dependencies are installed locally.

Frontend tooling must also run in the appropriate Compose service. Follow
`docs/development.md` for commands and `docs/verification.md` for test scope,
browser smoke tests, live-service checks, evidence recording, and cleanup.

For backend changes, add focused pytest coverage. For UI changes, rebuild assets
and test mobile and desktop widths. For auth/team changes, cover unauthenticated,
wrong-role, wrong-team, and valid access paths.

## Refactoring guardrails

- Preserve endpoint URLs, response shapes, form field names, and game JSON shape unless the task explicitly permits a breaking change.
- Prefer dependency seams and small repository/view extractions over a broad rewrite.
- Do not silently fix unrelated issues discovered during a task; report them separately.
- Treat `resources/` and `stats-data/` as runtime data, not source fixtures.

## Code Review Rules

### Active-team data isolation

- Flag changes that let an unauthenticated user, a caller with the wrong role, or a caller from another team read or modify protected records or files. Team-scoped operations must use the active team validated for the authenticated user and enforce that boundary on every record involved, including related records such as the event linked to a game.

### Compatibility with existing clients and data

- Flag changes that break existing routes, form or response contracts, or loading, editing, and autosaving previously saved game stats. Preserve the existing contract and support stored game JSON, or use an explicitly approved breaking change with a data migration where needed. Flag schema changes that rewrite an already-deployed migration instead of adding a new one.
- Flag application or regression paths that introduce a SQLite fallback. Historical schema and offline SQLite backup import and recovery remain supported.

### D1 reads on frequently used routes

- Flag changes that make a frequently used team-scoped query scan rows for unrelated teams, even if the returned results are correct. Filter by the validated team in parameterized SQL, reuse suitable indexes, and use query plans and available D1 row-read measurements to assess the impact of changed query shapes.
