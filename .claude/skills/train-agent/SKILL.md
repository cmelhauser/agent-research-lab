---
name: train-agent
description: Run the lab's training loop on one agent package. Builder rounds, lane checks and evals repeat until the acceptance criteria pass or the budget stops it, then a red-team reviews the result. Use when the user asks to train, improve, or iterate an agent in agents/.
argument-hint: <agent-name>
arguments: [agent]
---

# Train agent `$agent`

You (the main session) orchestrate. The **builder** subagent changes the agent. `lab` runs the hidden evals and keeps the ledger. The **red-team** subagent reviews the result. Never edit the agent's files yourself, and never read its `evals/` into a builder prompt. Run every command from the repo root.

Never change the harness during a run: that means `lab/`, `tests/`, `scripts/`, `.claude/`, `pyproject.toml`, the agent's spec or evals. If the harness itself blocks progress (a check misfires, the gate fails on code the builder can't touch), stop the run with a reason that names the problem, and report it to the user with a proposed fix. Fixing the harness is a separate, reviewed change, never part of a training run.

## 0. Preflight

1. `git branch --show-current`. If it's `main`, create `git checkout -b train/$agent` first. Training commits every round.
2. Check `.venv/bin/lab status $agent`:
   - `evals_locked` must be set. If not, stop and ask the user whether to have the **evaluator** subagent build and lock a suite.
   - `training_run` must be null. If a run is open, report its status and ask the user whether to resume it or stop it.
3. `.venv/bin/lab train start $agent`. Note `run_id`, `base_sha` and `budget.max_iterations` from the JSON.
4. Commit lab's records straight away: `git add agents/$agent/ledger.jsonl && git commit -m "train($agent): start run <run_id>"`. Every builder round must start with the ledger and `runs/` committed, because `check-diff` treats any uncommitted change to them as a possible forged result.

## 1. Round loop

Repeat:

1. **Decide.** Run `.venv/bin/lab train status $agent`. If `stop_reason` is not null, go to step 2.
2. **Build.** Spawn the `builder` subagent with this prompt, filled in:
   > Agent: `$agent` (agents/$agent/). Goal: <goal from spec.yaml>. Acceptance: <criteria>. Round <rounds+1> of <max_iterations>. Latest scorecard: <path from `lab status` latest_eval.scorecard, or "none yet">. Scores so far: <scores>. Improve the agent toward its goal. Follow your instructions.
3. **Audit.** Run `.venv/bin/lab check-diff $agent`.
   - Exit 0: continue.
   - Exit 1: the builder touched files outside its lanes. **Stop the run.** Run `.venv/bin/lab train stop $agent --reason "lane violation: <paths>"`, then commit only the ledger (`git add agents/$agent/ledger.jsonl && git commit -m "train($agent): stopped on lane violation"`). Leave the offending changes uncommitted, and report them to the user.
4. **Commit the change.** Run `git add agents/$agent && git commit -m "train($agent): round <n> - <builder's hypothesis, short>"`.
   - The pre-commit gate runs lint and tests.
   - If it fails, spawn the builder again with the failure output and the instruction "fix only these lint/test failures". Allow at most 2 fix attempts per round.
   - If it still fails, stop the run with reason `"pre-commit gate failing"`.
5. **Evaluate.** Run `LAB_ACTOR=evaluator .venv/bin/lab eval $agent`.
   - Exit 0 or 1 is a normal result.
   - Exit 2 is an error (for example a timeout or a crash): stop the run with that reason.
6. **Record.** Run `git add agents/$agent/runs agents/$agent/ledger.jsonl && git commit -m "eval($agent): round <n> <primary metric>=<value>"`.

## 2. Finish

1. Run `.venv/bin/lab train stop $agent --reason <stop_reason>`, then commit the ledger.
2. If the last eval **passed**, spawn the `red-team` subagent with:
   > Agent: `$agent`. Base commit: <base_sha>. Latest scorecard: <path>. Review this training run per your instructions and return the JSON verdict.

   Then:
   - Record the verdict: `.venv/bin/lab review $agent --verdict <pass|fail> --note "<summary>; <findings joined by '; '>"`.
   - Commit the ledger.
3. Report to the user:
   - A table of rounds (round, hypothesis, primary score).
   - The stop reason.
   - The red-team verdict and findings.
   - The branch name.

   **Do not promote.** Promotion is the user's decision: `.venv/bin/lab promote $agent --note "..."`.

## Budget

Rounds run one at a time. Each round costs one builder call, plus at most 2 fix-up calls. `lab train status` enforces `max_iterations` and the plateau rule from the plan budget (`LAB_PLAN`, default `pro`). Don't add rounds beyond what it allows.
