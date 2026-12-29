#!/bin/sh
set -eu

# Each run owns its bindings, containers, and network.
project="filmzone-test-$$"
compose() {
    docker compose -p "$project" -f docker-compose.test.yml "$@"
}

run_browser() {
    if compose up --build --no-deps --exit-code-from browser browser; then
        return 0
    fi

    if [ -n "${FILMZONE_TEST_ARTIFACTS:-}" ]; then
        mkdir -p "$FILMZONE_TEST_ARTIFACTS"
        compose cp browser:/app/test-results "$FILMZONE_TEST_ARTIFACTS" || true
        compose cp browser:/app/playwright-report "$FILMZONE_TEST_ARTIFACTS" || true
    fi
    return 1
}

cleanup() {
    status=$?
    trap - EXIT
    if [ "$status" -ne 0 ]; then
        compose logs --no-color migrate seed worker >&2 || true
    fi
    compose down --volumes --remove-orphans --rmi all || status=1
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

case "${1:-all}" in
    unit)
        compose run --rm --build unit
        ;;
    integration)
        compose up --build --wait worker
        compose run --rm --no-deps integration
        ;;
    browser)
        compose up --build --wait worker
        run_browser
        ;;
    all)
        compose run --rm --build unit
        compose up --build --wait worker
        compose run --rm --no-deps integration
        compose down --volumes
        compose up --no-build --wait worker
        run_browser
        ;;
    *)
        printf '%s\n' "Usage: $0 [unit|integration|browser|all]" >&2
        exit 2
        ;;
esac
compose logs --no-color worker
