#!/usr/bin/env bash
# Runs the Python tests (tests/) in a throwaway container with every service's packages.
# Usage: tools/test.sh [pytest arguments], e.g. tools/test.sh tests/test_reader_store.py -q
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -q -t lamplit-test tests >/dev/null
exec docker run --rm -v "$PWD":/src:ro -e PYTHONDONTWRITEBYTECODE=1 -e PYTEST_ADDOPTS="-p no:cacheprovider" lamplit-test python -m pytest "${@:-tests}"
