# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Supply-chain invariants for the GitHub Actions workflows.

A release workflow runs with repository write credentials. Pinning every action
to a full commit SHA means a retagged or compromised release cannot silently
change the code that runs there.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
PATTERN = re.compile(r"uses:\s*(?P<ref>[^\s#]+)")
SHA = re.compile(r"[0-9a-f]{40}")


def _workflows() -> list[Path]:
    return sorted(WORKFLOW_DIR.glob("*.yml"))


def test_workflow_files_exist() -> None:
    assert {path.name for path in _workflows()} >= {"ci.yml", "release.yml"}


@pytest.mark.parametrize("path", _workflows(), ids=lambda path: path.name)
def test_every_action_is_pinned_to_a_full_commit_sha(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    references = list(PATTERN.finditer(text))
    assert references, f"{path.name} has no action references"
    for match in references:
        ref = match.group("ref")
        _owner, separator, revision = ref.partition("@")
        assert separator, f"{path.name}: {ref} has no revision"
        assert SHA.fullmatch(revision), (
            f"{path.name}: {ref} must pin a 40-character commit SHA, not a tag or branch"
        )
        line = text[text.rfind("\n", 0, match.start()) + 1 : text.find("\n", match.end())]
        assert re.search(r"#\s*v?[\w][\w.\-/]*", line), (
            f"{path.name}: {ref} must keep a version comment such as # v4.4.0"
        )


def test_dependabot_covers_every_dependency_surface() -> None:
    path = Path(__file__).resolve().parents[2] / ".github" / "dependabot.yml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert config["version"] == 2
    ecosystems = {update["package-ecosystem"] for update in config["updates"]}
    assert {"uv", "npm", "github-actions", "docker"} <= ecosystems


def test_release_tests_before_it_builds() -> None:
    workflow = yaml.safe_load((WORKFLOW_DIR / "release.yml").read_text(encoding="utf-8"))
    jobs = workflow["jobs"]
    assert jobs["build"]["needs"] == "test"
    assert any("pytest" in step.get("run", "") for step in jobs["test"]["steps"])


def test_release_publishes_an_attested_container() -> None:
    workflow = yaml.safe_load((WORKFLOW_DIR / "release.yml").read_text(encoding="utf-8"))
    container = workflow["jobs"]["container"]
    assert container["permissions"]["packages"] == "write"
    assert container["permissions"]["id-token"] == "write"
    assert container["permissions"]["attestations"] == "write"

    steps = {step.get("name"): step for step in container["steps"]}
    build = steps["Build and push"]
    with_ = build["with"]
    assert with_["push"] is True
    assert with_["provenance"] == "mode=max"
    assert with_["sbom"] is True
    assert "attest-build-provenance" in steps["Attest the image"]["uses"]
    smoke = steps["Smoke-test the published image"]["run"]
    assert "/api/health" in smoke
    assert "VTR_FAKE_PROVIDERS=1" in smoke
