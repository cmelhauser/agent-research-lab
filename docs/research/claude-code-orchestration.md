# Claude Code orchestration on a Pro plan

Research notes (2026-10-11) for milestone 2, the training loop. Sources are at the end. Items marked **unverified** need checking before we rely on them.

## Enforcing "only the evaluator edits evals"

- **Subagent frontmatter can't scope paths.** `.claude/agents/*.md` supports `tools` and `disallowedTools` per tool only. Subagents inherit the parent's permission rules.
- **Deny rules don't work for this.** They're global, and an allow rule can't carve out an exception. A deny on `evals/**` would block the evaluator too.
- **Use a `PreToolUse` hook** in `.claude/settings.json` on `Edit`, `Write` and `Bash`. Hook input JSON includes `tool_name`, `tool_input` and `cwd`, plus `agent_type` and `agent_id` when the call comes from a subagent. (Updated 2026-10-18: the matcher as built is `Edit|Write|MultiEdit|NotebookEdit|Read|Grep|Glob|Bash`, so reads are guarded too, and the hook is `lab/guard.py`.)
  - Exit `2` blocks the call, and stderr is shown to Claude.
  - Any exit code other than 0 or 2 lets the call through, so the guard must exit 2 on its own internal errors.
  - Project-settings hooks fire inside subagents and in `claude -p`.
- **Read and Edit rules don't stop a Python subprocess from writing files.** The `lab` integrity checks (hash lock, ledger) are the backstop for anything the hook misses.
- **Pin cheaper models per role.** Subagents inherit the session model unless frontmatter sets `model:` (`haiku`, `sonnet`, `opus`, `inherit` or a model ID). Pin mechanical roles to cheaper models.

## Skills, workflows, headless runs

- **Skills:** `.claude/skills/<name>/SKILL.md` frontmatter includes `name`, `description`, `argument-hint`, `arguments`, `allowed-tools`, `model`, `context: fork` and `agent: <subagent>`.
  - Arguments are available as `$ARGUMENTS`, `$0`, or named `$name`.
  - **Unverified:** whether a forked skill inherits the subagent's hooks.
- **Workflows:**
  - Saved scripts live in `.claude/workflows/<name>.js`. Each starts with `export const meta = {...}` and uses `agent()`, `parallel()`, `pipeline()`, `phase()` and `log()`.
  - On Pro they must be enabled in `/config`. The default size guideline is "small" (under 5 agents).
  - Concurrency is capped by `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS`.
  - Headless runs need `Workflow` in the allow rules.
- **Headless runs:** `claude -p` uses the logged-in subscription unless `ANTHROPIC_API_KEY` is set (which overrides the login) or `--bare` is used.
  - Useful flags: `--output-format json`, `--json-schema`, `--max-turns`, `--allowedTools`, `--disallowedTools`, `--permission-mode`, `--agents`, `--model`.
- **Agent SDK:** its docs point to API keys, and the policy bars third-party products from offering claude.ai login. **Decision:** drive automation through `claude -p` as a subprocess, not the SDK, so the work stays on the subscription.

## Cloud sessions and routines

- **Pro includes both.** Both count against plan usage.
  - Routines are a research preview: at least 1 hour between scheduled runs, and they run unattended with no permission prompts.
- **Setup script:** runs at session start and is cached if it finishes in about 5 minutes. Put `pip install -e '.[dev]'` there.
  - Commit `.claude/settings.json` and the hook script so the guard loads in the cloud. (Updated 2026-10-18: there is no `.claude/hooks/`; the hook is `lab/guard.py`, which `settings.json` runs with the system `python3`.)
- **Network:** the default "Trusted" allowlist does **not** include `api.coinbase.com`, `api.exchange.coinbase.com`, `api.binance.us`, `data.binance.vision`, `api.stlouisfed.org` or `api.llama.fi`. Use the **Custom** level with those hosts plus the default package registries.
  - **Unverified:** whether these APIs accept traffic from Anthropic's cloud IP addresses. Test with `curl` in a session.
- **Secrets:** store API keys as network secrets, not environment variables. Environment variables are visible to anyone who uses the environment.

## Pro usage

- Pro has a 5-hour session window and a weekly limit, shared between Claude and Claude Code. Exact numbers aren't published, so check `/usage`.
- Keep fan-out at 5 agents or fewer (matches `lab/budget.py`) and pin cheaper models for mechanical roles.

## Sources

code.claude.com/docs/en/ — `sub-agents`, `hooks`, `permissions`, `skills`, `workflows`, `headless`, `cli-reference`, `agent-sdk/overview`, `claude-code-on-the-web`, `routines`, `cloud-environments`, `costs`, `model-config`; support.claude.com/en/articles/11145838
