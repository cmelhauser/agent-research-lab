"""The watchdog for the hourly launchd jobs: pure checks, healing and the command."""

import argparse
import os
import subprocess

import pytest

from lab.paper import cli, watchdog

PAPER, RECORD = watchdog.LABELS["paper"], watchdog.LABELS["record"]
BOTH = f"-\t0\t{PAPER}\n-\t0\t{RECORD}\n"
FRESH = {"paper": 0.5, "record": 0.5}


def test_loaded_labels_take_the_last_column_and_skip_blank_lines():
    """The label is the last column of `launchctl list`."""
    assert watchdog.loaded_labels(f"PID\tStatus\tLabel\n123\t0\tcom.x\n\n-\t0\t{PAPER}\n") == {
        "Label",
        "com.x",
        PAPER,
    }


def test_two_loaded_jobs_with_fresh_logs_are_clear():
    """Nothing is reported when both jobs are loaded and recent."""
    assert not watchdog.inspect(BOTH, FRESH)
    assert "both hourly jobs are loaded" in watchdog.watchdog_text([], [])


@pytest.mark.parametrize(
    ("listing", "ages", "expected"),
    [
        (f"-\t0\t{PAPER}\n", FRESH, [("record", True)]),
        ("", FRESH, [("paper", True), ("record", True)]),
        (BOTH, {"paper": 3.0, "record": 3.01}, [("record", False)]),
        (BOTH, {"paper": None, "record": 0.0}, [("paper", False)]),
    ],
    ids=["record-unloaded", "none-loaded", "stale-just-over-limit", "log-missing"],
)
def test_each_failure_is_named_with_whether_a_reload_can_fix_it(listing, ages, expected):
    """Unloaded jobs are fixable; a stale or missing log needs a human; exactly the limit is still fine."""
    assert [(f.job, f.fixable) for f in watchdog.inspect(listing, ages)] == expected


def test_log_ages_are_hours_since_the_last_write_or_none(tmp_path):
    """A log written two hours ago has age two; a missing one has none."""
    (tmp_path / "data" / "logs").mkdir(parents=True)
    log = tmp_path / watchdog.LOGS["paper"]
    log.write_text("x", encoding="utf-8")
    os.utime(log, (1000.0, 1000.0))
    assert watchdog.log_ages(tmp_path, 1000.0 + 7200) == {"paper": 2.0, "record": None}


def test_heal_reloads_what_has_a_plist_and_says_when_it_cannot(tmp_path):
    """Bootstrap runs for a present plist, a failure is reported, a missing plist names the installer."""
    (tmp_path / f"{PAPER}.plist").write_text("x", encoding="utf-8")
    calls = []

    def launchctl(args):
        calls.append(args)
        return 0, ""

    found = watchdog.inspect("", FRESH)
    lines, fixed = watchdog.heal(found, tmp_path, "gui/501", launchctl)
    assert calls == [["bootstrap", "gui/501", str(tmp_path / f"{PAPER}.plist")]]
    assert fixed == {"paper"}
    assert lines[0] == "paper: reloaded"
    assert "install-recorder.sh" in lines[1]
    failed, none = watchdog.heal(found[:1], tmp_path, "gui/501", lambda _: (5, "boom\n"))
    assert failed == ["paper: reload failed (boom)"]
    assert none == set()
    assert watchdog.heal(watchdog.inspect(BOTH, {"paper": 9.0, "record": 0.0}), tmp_path, "d", launchctl) == (
        [],
        set(),
    )
    assert "install-paper.sh" in watchdog.heal(found[:1], tmp_path / "none", "d", launchctl)[0][0]


def test_the_report_lists_each_finding_then_what_was_done():
    """The text shows findings first and the actions indented under them."""
    found = watchdog.inspect("", FRESH)
    text = watchdog.watchdog_text(found, ["paper: reloaded"])
    assert text.splitlines()[0].startswith("WATCHDOG paper:")
    assert text.splitlines()[-1] == "  paper: reloaded"


def test_now_seconds_is_the_clock():
    """The clock seam returns a plausible epoch time."""
    assert watchdog.now_seconds() > 1.7e9


def args_for(tmp_path, heal):
    """Namespace for the command."""
    return argparse.Namespace(heal=heal, agents_dir=str(tmp_path / "agents"))


def test_the_command_is_clear_when_everything_runs(tmp_path, monkeypatch, capsys):
    """Exit 0, no log entry and no notification when both jobs are fine."""
    monkeypatch.setattr(cli, "run_launchctl", lambda a: (0, BOTH))
    monkeypatch.setattr(watchdog, "log_ages", lambda root, moment: FRESH)
    monkeypatch.setattr(cli, "notify", lambda m: pytest.fail("no notification expected"))
    assert cli.cmd_watchdog(tmp_path, args_for(tmp_path, True)) == 0
    assert "both hourly jobs are loaded" in capsys.readouterr().out
    assert not (tmp_path / "data" / "logs" / "watchdog.log").exists()


def test_the_command_reloads_notifies_logs_and_exits_clean_when_healed(tmp_path, monkeypatch, capsys):
    """An unloaded job with a plist is reloaded, the problem is logged and notified, and the exit is 0."""
    agents = tmp_path / "agents"
    agents.mkdir()
    for label in (PAPER, RECORD):
        (agents / f"{label}.plist").write_text("x", encoding="utf-8")
    seen = []

    def launchctl(args):
        seen.append(args[0])
        return 0, ""

    messages = []
    monkeypatch.setattr(cli, "run_launchctl", launchctl)
    monkeypatch.setattr(watchdog, "log_ages", lambda root, moment: FRESH)
    monkeypatch.setattr(cli, "notify", messages.append)
    assert cli.cmd_watchdog(tmp_path, args_for(tmp_path, True)) == 0
    assert seen == ["list", "bootstrap", "bootstrap"]
    assert "paper: reloaded" in capsys.readouterr().out
    logged = (tmp_path / "data" / "logs" / "watchdog.log").read_text(encoding="utf-8")
    assert "not loaded" in logged
    assert logged.startswith("20")
    assert len(messages) == 1


def test_the_command_exits_one_without_heal_or_when_the_log_is_stale(tmp_path, monkeypatch):
    """Reporting alone does not fix anything, and a stale log is never fixable by a reload."""
    monkeypatch.setattr(cli, "notify", lambda m: None)
    monkeypatch.setattr(watchdog, "log_ages", lambda root, moment: FRESH)
    monkeypatch.setattr(cli, "run_launchctl", lambda a: (0, ""))
    assert cli.cmd_watchdog(tmp_path, args_for(tmp_path, False)) == 1
    monkeypatch.setattr(cli, "run_launchctl", lambda a: (0, BOTH))
    monkeypatch.setattr(watchdog, "log_ages", lambda root, moment: {"paper": 9.0, "record": 0.1})
    assert cli.cmd_watchdog(tmp_path, args_for(tmp_path, True)) == 1


def test_run_launchctl_returns_code_and_output_and_survives_a_missing_binary(monkeypatch):
    """Combined output on success; code 127 when the program cannot start or times out."""
    done = subprocess.CompletedProcess([], 3, stdout="out", stderr="err")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: done)
    assert cli.run_launchctl(["list"]) == (3, "outerr")

    def missing(*a, **k):
        raise FileNotFoundError("no launchctl")

    monkeypatch.setattr(subprocess, "run", missing)
    assert cli.run_launchctl(["list"]) == (127, "no launchctl")


def test_notify_quotes_the_message_and_swallows_errors(monkeypatch):
    """The AppleScript carries a JSON-quoted message; a missing osascript is not an error."""
    sent = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: sent.append(cmd))
    cli.notify('say "hi"')
    assert sent[0][:2] == ["osascript", "-e"]
    assert 'display notification "say \\"hi\\"" with title' in sent[0][2]

    def missing(*a, **k):
        raise subprocess.TimeoutExpired("osascript", 10)

    monkeypatch.setattr(subprocess, "run", missing)
    cli.notify("x")
