#!/usr/bin/env bash
# All quality gates: lint (ruff + pylint 10/10), format, tests with 100% branch coverage.
# Used by the pre-commit hook and by CI, so both enforce exactly the same checks.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; else PY=python; fi

echo "==> ruff lint";   "$PY" -m ruff check .
echo "==> ruff format"; "$PY" -m ruff format --check .
echo "==> pylint";      "$PY" -m pylint lab
"$PY" -m pylint --recursive=y tests agents --disable=missing-function-docstring,redefined-outer-name
echo "==> pytest";      "$PY" -m pytest -q
