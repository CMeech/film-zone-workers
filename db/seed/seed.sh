#!/bin/sh
set -eu

marker=/app/.wrangler/state/.filmzone-seeded
if [ -f "$marker" ]; then
    printf '%s\n' 'FilmZone development fixtures already initialized.'
    exit 0
fi

# Write objects before their metadata. Re-running an interrupted first seed
# uploads the same fixture keys and leaves any committed fixture rows intact.
.venv/bin/python db/seed/seed.py > /tmp/filmzone-seed.sql
uv run --no-sync pywrangler r2 object put filmzone-local/team-101/00000000000000000000000000000601 --local --file=tests/browser/fixtures/team-guide.pdf
printf 'pptx test' > /tmp/rotation.pptx
uv run --no-sync pywrangler r2 object put filmzone-local/team-101/00000000000000000000000000000603 --local --file=/tmp/rotation.pptx
uv run --no-sync pywrangler d1 execute filmzone-local --local --file=/tmp/filmzone-seed.sql
touch "$marker"
