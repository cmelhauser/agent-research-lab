#!/usr/bin/env bash
# Quality gates: lint (ruff + pylint 10/10), format, tests with 100% branch coverage.
# Used by the pre-commit hook and by CI, so both enforce exactly the same checks.
#   scripts/check.sh            every gate (pre-commit)
#   scripts/check.sh lint       source-tracking, ruff, format and pylint only
#   scripts/check.sh test       tests and the coverage gate only
#   scripts/check.sh test --no-cov   tests without the coverage gate (extra args go to pytest)
set -euo pipefail
cd "$(dirname "$0")/.."
stage="${1:-all}"
[[ $# -gt 0 ]] && shift
# Hooks run with GIT_INDEX_FILE etc. set; never let them leak into tests or tools.
while IFS= read -r var; do unset "$var"; done < <(env | sed -n 's/^\(GIT_[A-Z_]*\)=.*/\1/p')
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; else PY=python3; fi

lint() {
  echo "==> source files tracked"
  ignored=$(git ls-files --others --ignored --exclude-standard -- lab tests agents scripts | grep -vE '(__pycache__|\.pyc$)' || true)
  if [[ -n "$ignored" ]]; then echo "source files are gitignored and would not be committed:"; echo "$ignored"; exit 1; fi
  echo "==> ruff lint";   "$PY" -m ruff check .
  echo "==> ruff format"; "$PY" -m ruff format --check .
  echo "==> pylint";      "$PY" -m pylint lab
  "$PY" -m pylint --recursive=y tests agents --disable=missing-function-docstring,redefined-outer-name
}

tests() {
  # A shared data directory (swarm worktrees) must never be reachable from tests.
  unset LAB_DATA_DIR
  echo "==> pytest";      "$PY" -m pytest -q -n auto "$@"
}

case "$stage" in
  lint) lint ;;
  test) tests "$@" ;;
  all) lint; tests "$@" ;;
  *) echo "usage: scripts/check.sh [lint|test|all] [pytest args]" >&2; exit 2 ;;
esac
