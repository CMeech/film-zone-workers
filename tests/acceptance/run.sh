#!/bin/sh
set -eu

# A fresh project per run prevents cleanup from touching other Compose stacks.
project="filmzone-acceptance-$$"
compose() {
    docker compose -p "$project" -f docker-compose.acceptance.yml "$@"
}

cleanup() {
    status=$?
    trap - EXIT
    if ! compose down --volumes --remove-orphans --rmi all; then
        exit 1
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

git rev-parse HEAD
compose build worker unit browser
result=0
compose run --rm --no-deps unit || result=1
compose up --no-build --wait worker
compose run --rm --no-deps integration || result=1
compose logs --no-color worker

# Start Playwright against freshly migrated and seeded bindings.
compose down --volumes
compose up --no-build --wait worker
compose run --rm --no-deps browser --grep-invert '@restart-' || result=1

if compose run --rm --no-deps browser --project desktop --grep '@restart-prepare'; then
    # restart targets the Worker only, retaining both bindings and never running seed.
    compose restart worker
    compose up --no-build --no-deps --wait worker
    compose run --rm --no-deps browser --project desktop --grep '@restart-verify' || result=1
else
    printf '%s\n' 'Restart verification could not run because persistence preparation failed.' >&2
    result=1
fi

compose logs --no-color worker
exit "$result"
