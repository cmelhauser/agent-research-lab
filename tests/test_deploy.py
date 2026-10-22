"""The AWS deployment draft keeps its safe defaults and carries no secret."""

import re
import subprocess
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "aws"


def test_the_template_defaults_to_a_dry_run_with_the_live_switch_off_and_holds_no_secret():
    template = (DEPLOY / "template.yaml").read_text(encoding="utf-8")
    mode = re.search(r"  Mode:\n    Type: String\n    Default: (\w+)", template)
    live = re.search(r'  LiveSwitch:\n    Type: String\n    Default: "(\d)"', template)
    halt = re.search(r'  Halt:\n    Type: String\n    Default: "(\d)"', template)
    assert mode.group(1) == "dry"
    assert live.group(1) == "0"
    assert halt.group(1) == "0"
    secrets = re.findall(r"SecretString: '(.*)'", template)
    assert secrets
    assert all(
        "REPLACE-ME" in s and re.fullmatch(r"[^A-Za-z0-9]*(?:\"\w+\":\"REPLACE-ME\",?)+[^A-Za-z0-9]*", s)
        for s in secrets
    )
    assert (
        "AssignPublicIp: ENABLED" in template
    )  # the task has to reach the exchange; there is no ingress rule
    assert "Ingress" not in template


def test_the_image_bakes_in_no_key_and_the_run_script_is_valid_shell_that_never_prints_the_environment():
    dockerfile = (DEPLOY / "Dockerfile").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(ENV|ARG)\s+\w*(KEY|SECRET|TOKEN)", dockerfile, re.MULTILINE)
    script = DEPLOY / "run.sh"
    assert subprocess.run(["bash", "-n", str(script)], check=False).returncode == 0
    text = script.read_text(encoding="utf-8")
    assert not re.search(r"^\s*(env|printenv|set)\s*$", text, re.MULTILINE)
    assert "--live" in text
    assert "LAB_EXECUTE:-dry" in text  # the default is a dry run
