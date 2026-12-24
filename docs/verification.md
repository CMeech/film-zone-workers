# FilmZone verification workflow

Run automated and browser checks through Docker Compose. Start with the
smallest relevant suite, then run `sh tests/integration/run.sh` before handing
off a change.

## Expected scope

- Use focused pytest checks for backend changes. Exercise D1 behavior through
  the local Wrangler Worker.
- Use anonymous, wrong-role, wrong-team, and authorized cases for changes to
  auth and team context. Check that a denied write leaves the record intact.
- Rebuild assets for UI changes and verify at representative mobile and desktop
  widths. The critical Playwright suite uses 390×844 and 1440×900.
- For startup or fixture changes, verify fresh migrations, initial data,
  restart persistence, and the explicit development reset.
- Add a local browser smoke check when a change affects a route outside the
  automated browser suite.

## Browser smoke test

Use the [development workflow](development.md) and a disposable Compose project
with synthetic data. Sign in with a user who belongs to a team, confirm that
the dashboard renders and the background announcements request succeeds, and
exercise the affected route at mobile and desktop widths. Inspect the browser
console and Worker logs for failed requests. Keep the expected failures from
any deliberate negative checks distinct from unexpected errors.

## Test data and cleanup

The regression runner gives each run a new Compose project and removes its
containers and volumes on exit. Use the same isolation for manual tests.
Keep local development volumes, legacy database files, and uploaded runtime
resources outside verification.

## Verification evidence

Record the revision, Compose commands, counts and warnings, live service
scenarios, browser routes and viewport sizes, console and Worker results,
skipped checks, and cleanup status in the Plane ticket. Distinguish tests
written from tests executed.
