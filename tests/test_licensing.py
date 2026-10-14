"""Licence and credit files stay in step with the package metadata."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_license_notice_and_metadata_agree():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert meta["license"] == "MIT"
    assert set(meta["license-files"]) == {"LICENSE", "NOTICE"}
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    assert "Christopher Melhauser" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_the_credit_to_bvanhou_appears_wherever_the_project_is_described():
    for name in ("NOTICE", "README.md", "CLAUDE.md", "docs/PLAN.md"):
        assert "bvanhou" in (ROOT / name).read_text(encoding="utf-8"), name
