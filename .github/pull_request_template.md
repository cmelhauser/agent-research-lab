## What and why

<!-- One change per pull request. What does it do, and why? -->

## Checklist

- [ ] `scripts/check.sh` passes locally (ruff, format, pylint 10/10, 100% coverage)
- [ ] Docs updated if behaviour, commands or criteria changed (`README.md`, `CLAUDE.md`, `docs/PLAN.md`)
- [ ] No eval-suite contents in any builder prompt; the 2025 holdout was not read
- [ ] No ledger lines or scorecards deleted or rewritten
- [ ] If an eval case was corrected: re-locked with a note naming it, and described above
- [ ] Training results (if any) are recorded under `docs/research/results/`
