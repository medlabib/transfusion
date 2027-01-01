#!/usr/bin/env bash
# Run the same checks locally and in CI from any working directory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v blood >/dev/null; then
  echo "Blood 0.0.30 is required. See README.md." >&2
  exit 1
fi
if ! blood --version | grep -Eq '^blood 0\.0\.30([[:space:]]|$)'; then
  echo "Use the pinned Blood 0.0.30 toolchain." >&2
  exit 1
fi
if ! "${BLOOD_CC:-clang}" --version >/dev/null 2>&1; then
  echo "Clang 16+ is required (or set BLOOD_CC)." >&2
  exit 1
fi
python="${PYTHON:-python3}"
if ! "$python" -c 'import pytest, graphql' 2>/dev/null; then
  echo "Install test dependencies: $python -m pip install -r requirements-test.txt" >&2
  exit 1
fi

blood pkg lock
blood check --all-errors
blood test
blood build --release -o transfusion
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 TRANSFUSION_BIN="$PWD/transfusion" \
  "$python" -m pytest -q ports/query_spec/test_query_spec.py tests/test_e2e.py
