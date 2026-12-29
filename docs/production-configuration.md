# Production configuration

Configure the deployed Worker separately from the local Wrangler environment.
Production requires the `DB` D1 binding, the private `RESOURCES` R2 bucket,
the `ASSETS` static assets binding, and two rate limit bindings. Configure
each limiter with a distinct namespace ID before deploying. Requests
subject to a missing limiter receive HTTP 503.

| Binding | Requests per client IP per Cloudflare location |
| --- | --- |
| `GENERAL_RATE_LIMITER` | 200 per 10 seconds for all requests except sign-in POSTs, including static assets |
| `SIGN_IN_RATE_LIMITER` | 60 per 60 seconds across both sign-in POST endpoints |

FilmZone lazily initializes the D1 binding on the first request routed to Flask in each isolate.
This had to be done since CloudFlare was running the app code during development. At that point,
the bindings are not available yet.
The local Wrangler configuration uses synthetic bindings for development.

| Setting | Purpose |
| --- | --- |
| `FILMZONE_ENV` | Set to `production` to enable production configuration validation. |
| `FLASK_SECRET_KEY` | Private random Worker secret used to sign sessions. |
| `HMAC_SECRET_KEY` | Separate private Worker secret used for credentials. Keep it stable because changing it invalidates stored credentials. |
| `ADMIN_USERNAME` | Username for the first administrator. |
| `ADMIN_PASSWORD` | Private Worker secret for the first administrator's password. |
| `ADMIN_DISPLAY_NAME` | Display name for the first administrator. |
| `SESSION_COOKIE_SECURE` | Defaults to true in production. |
| `SESSION_COOKIE_DOMAIN` | Domain of the deployed FilmZone hostname. |
| `SESSION_COOKIE_SAMESITE` | Defaults to `Strict`. |
| `SESSION_COOKIE_NAME` | Defaults to `session`. |

Set all three administrator bindings before opening `/user/initialize` on
a freshly migrated D1 database. Once an administrator exists, the route
redirects to the dashboard without creating another account.

D1 stores authentication sessions shared by Worker instances. The Worker
applies the sign-in rate limit before dispatching sign-in POSTs to Flask.

For legacy VPS recovery, use the independent rollback procedure, preserved
backup, and the application revision that produced it. The historical SQL
migrations remain in `db/migrations/` for backup inspection and import.
