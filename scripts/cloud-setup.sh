#!/usr/bin/env bash
# Setup script for Claude Code cloud environments (paste into the environment's
# setup script, or run it at session start). Must finish in about 5 minutes to be cached.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/pip install -q -e '.[dev]'
git config core.hooksPath .githooks
