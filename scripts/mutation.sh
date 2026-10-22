#!/usr/bin/env bash
# Mutation testing of the money path (lab/execution/ and lab/paper/pilot.py; see [tool.mutmut] in pyproject.toml).
# A mutant is a small deliberate bug; a surviving mutant is a bug the tests would not have caught. This is
# slow (about ten minutes) and is run on demand and before any capital step, not in the pre-commit hook.
#   scripts/mutation.sh              run every mutant, then compare the survivors with the reviewed list
#   scripts/mutation.sh "lab.paper.pilot.*"   run only mutants whose name matches
# The reviewed list (docs/research/mutation-equivalents.txt) holds the survivors that were read one by one and
# judged equivalent (the changed code behaves identically, e.g. a time-zone name's case or a default argument).
# A survivor that is not on the list fails the run: write the test that kills it, or review it and add it.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -x .venv/bin/mutmut ]]; then MUTMUT=.venv/bin/mutmut; else MUTMUT=mutmut; fi
"$MUTMUT" run --max-children "${MUTATION_JOBS:-4}" "$@" || true
survivors=$("$MUTMUT" results | sed -n 's/^ *\(.*\): survived$/\1/p' | sort)
reviewed=$(grep -v '^#' docs/research/mutation-equivalents.txt | grep -v '^$' | sort || true)
new=$(comm -23 <(printf '%s\n' "$survivors") <(printf '%s\n' "$reviewed") | grep -v '^$' || true)
total=$(printf '%s\n' "$survivors" | grep -c . || true)
echo "survivors: $total (reviewed as equivalent: $(printf '%s\n' "$reviewed" | grep -c . || true))"
if [[ -n "$new" ]]; then
  echo "survivors not on the reviewed list:"
  printf '%s\n' "$new"
  exit 1
fi
echo "every surviving mutant has been reviewed"
