# FilmZone architecture

FilmZone renders Jinja pages through Flask running in a Python Worker. Wrangler
serves the same entry point in local development. Static assets are built with
esbuild and Tailwind and served through the Workers assets binding.

| Path | Responsibility |
| --- | --- |
| `src/worker.py` | Worker entry point, binding validation, static assets, and rate limiting |
| `libs/init/init_app.py` | Flask factory and blueprint, template, and security setup |
| `features/<name>/` | Feature routes, repositories, and data objects |
| `features/db/db.py` | Parameterized D1 access through request-local bindings |
| `libs/auth/` | Authentication, role authorization, and active-team decorators |
| `config/` | Typed configuration |
| `db/migrations/` | Ordered SQL migrations with historical dbmate markers |
| `schemas/game_schema.json` | Contract for persisted game statistics |
| `templates/` and `assets/` | Jinja templates and browser asset source |
| `tests/` | Pure pytest, HTTP integration with local Wrangler, and Chromium |
| `resources/` and `stats-data/` | Legacy runtime data |

## Feature inventory

- Dashboard, news announcements, calendar, and roster for the active team.
- User and player-access creation, team selection and membership, and password reset.
- Game schedules, film links, statistics, and coaching controls.
- Team PDF and PPTX upload, list, view or download, and deletion.
- Authenticated whiteboard and Set Explorer browser tools.
- Unauthenticated `/actuator/health` for the Compose health check.

## Requests and team isolation

Named users sign in with a username and password. Players use an access code.
The Worker limits requests by Cloudflare client IP before asset or Flask
dispatch. Only sign-in POSTs use a separate counter.
FilmZone verifies the HMAC credential digest, stores an opaque session token
and profile in D1, and puts the token in a signed Flask session cookie. The
HTTP-only `activeTeamId` cookie selects the active team.

On protected requests, `require_auth` loads the session into Flask `g`.
`pre_authorize` checks roles and `team_required` validates membership before
setting the active team. Views and repositories also enforce ownership of
addressed records. Browser writes use protected forms or the CSRF token header.

## Persistence

D1 stores users, teams, rosters, announcements, events, games, resource
metadata, and authentication sessions. Games store their statistics as JSON
and may reference an event. Repositories use bound SQL parameters and return
model objects or tuples. Groups of writes that must commit together use a
single D1 batch. Account changes revoke affected sessions, and logout
invalidates the stored token.

Private files live in R2 under team-scoped keys. Flask checks ownership before
access and applies content disposition and cache headers. Upload and delete
paths account for partial failure across the object store and database.

The local image extracts the forward SQL from historical migrations and
applies it through Wrangler. Production is configured with its own D1 and R2
bindings. SQLite remains relevant to offline legacy backup import and
independent VPS recovery.

## Browser lifecycle

Jinja renders the page shell. Page components register with Alpine's CSP
build and use same-origin requests. The server generates a request-local CSP
nonce and sets private cache headers for authenticated responses. Game tracking
debounces whole-document autosaves and uses the last successful write when
two editors save concurrently.

The asset build bundles JavaScript under `assets/js/components/` and builds
Tailwind and daisyUI from `assets/css/input.css`. The base navigation template
loads the shared Alpine and GSAP bundles, and feature templates load their
page-specific components. The CSP allows YouTube and Office viewer frames.
