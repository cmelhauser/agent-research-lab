"""The CI workflow stays cheap and in step with scripts/check.sh."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
STAGES = {"lint", "test", "all"}


def commands(job):
    return [step["run"] for step in job["steps"] if "run" in step]


def test_every_job_runs_a_real_check_stage():
    for name, job in WORKFLOW["jobs"].items():
        calls = [c for c in commands(job) if "scripts/check.sh" in c]
        assert calls, name
        for call in calls:
            stage = re.search(r"scripts/check\.sh (\w+)", call).group(1)
            assert stage in STAGES, (name, call)


def test_lint_runs_once_and_coverage_runs_in_exactly_one_test_job():
    jobs = WORKFLOW["jobs"]
    assert any("check.sh lint" in c for c in commands(jobs["lint"]))
    assert all("check.sh lint" not in c for c in commands(jobs["test"]))
    included = jobs["test"]["strategy"]["matrix"]["include"]
    with_coverage = [entry for entry in included if "--no-cov" not in entry["pytest-args"]]
    assert len(with_coverage) == 1


def test_expensive_runners_are_not_part_of_per_change_runs():
    jobs = WORKFLOW["jobs"]
    assert jobs["lint"]["runs-on"] == jobs["test"]["runs-on"] == "ubuntu-latest"
    assert "macos" in str(jobs["portability"]["strategy"]["matrix"])
    assert jobs["portability"]["if"] == "github.event_name == 'workflow_dispatch'"
    assert "schedule" not in str(WORKFLOW.get("on", WORKFLOW.get(True)))
    assert WORKFLOW["concurrency"]["cancel-in-progress"] is True
