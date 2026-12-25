"""Check the release gates offline, including tag races. No GitHub writes."""

import json
from itertools import pairwise
from pathlib import Path
from subprocess import CalledProcessError
from unittest.mock import patch

import pytest
import yaml
from awesomeversion import AwesomeVersion
from homeassistant.const import __version__

from scripts import release

if __version__ == "2026.12.3":
    from homeassistant.components.marketplace.utils.version import is_newer_version

WORKFLOWS = Path(__file__).parents[1] / ".github/workflows"


def workflow(name):
    return yaml.load((WORKFLOWS / f"{name}.yml").read_text(), Loader=yaml.BaseLoader)


@pytest.mark.parametrize(("name", "branch"), [("beta", "beta"), ("stable", "main")])
def test_release_requires_all_checks(name, branch):
    gate = workflow(name + "_release")
    assert gate["on"] == {"push": {"branches": [branch]}}
    jobs = gate["jobs"]
    assert jobs["checks"]["uses"] == "./.github/workflows/lint_test.yml"
    assert jobs["release"]["needs"] == "checks"
    assert jobs["release"]["if"] == (
        "github.event_name == 'push' && startsWith(github.event.head_commit.message, 'release: v')"
    )
    assert jobs["release"]["uses"] == "./.github/workflows/publish.yml"
    checks = workflow("lint_test")["jobs"]
    assert {"lint", "test", "marketplace", "hassfest"} <= checks.keys()
    assert checks["test"]["strategy"]["matrix"]["python-version"] == ["3.13", "3.14"]
    assert checks["compatibility"]["strategy"]["matrix"]["include"] == [
        {"python": "3.13", "ha": "2024.12.0"},
        {"python": "3.14", "ha": "2026.12.3"},
    ]
    for job in checks.values():
        assert "continue-on-error" not in job and "if" not in job
    assert set(workflow("publish")["on"]) == {"workflow_call"}
    hacs = workflow("hacs_validate")["jobs"]["hacs_validation"]["steps"][-1]
    assert hacs["env"]["REPOSITORY_REF"] == "${{ github.sha }}"
    assert "ignore" not in hacs["with"]


@pytest.mark.parametrize(
    ("branch", "version", "previous", "tags", "message"),
    [
        ("beta", "1.1.12-beta.5", "1.1.12b4", [], "docs: update instructions"),
        ("beta", "1.1.12-beta.5", "1.1.12b4", [], "release: v1.1.12-beta.6"),
        ("beta", "1.1.12-beta.5", "1.1.12-beta.5", [], None),
        ("beta", "1.1.12-beta.5", "1.1.12b4", ["v1.1.12-beta.5"], None),
        ("beta", "1.1.12-beta.5", "1.1.12b4", ["v1.1.12b10"], None),
        ("beta", "1.1.12-beta.5", "1.1.12b4", ["v1.1.12"], None),
        ("main", "1.1.12-beta.5", "1.1.11", [], None),
        ("beta", "1.1.12", "1.1.11", [], None),
        ("dev", "1.1.12-beta.5", "1.1.11", [], None),
        ("beta", "1.1.12b5", "1.1.12b4", [], None),
        ("beta", "1.1.12-beta.05", "1.1.12b4", [], None),
        ("beta", "1.1.12-beta.4", "1.1.12b4", [], None),
        ("beta", "1.1.12-beta.5", "1.1.12b4", ["v1.1.12b5"], None),
        ("beta", "1.1.12-beta.6", "1.1.12-beta.5", ["v1.1.12-beta.10"], None),
        ("main", "1.1.12-rc1", "1.1.11", [], None),
    ],
)
def test_reject_invalid_release(branch, version, previous, tags, message):
    with pytest.raises(ValueError):
        release.validate(
            branch, message or f"release: v{version}", version, previous, tags
        )


@pytest.mark.parametrize(
    ("branch", "version"), [("beta", "1.1.12-beta.5"), ("main", "1.1.12")]
)
def test_publish_create_only(tmp_path, monkeypatch, branch, version):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(release, "MANIFEST", "manifest.json")
    Path("manifest.json").write_text(json.dumps({"version": version}))
    sha = "a" * 40
    event = {
        "ref": f"refs/heads/{branch}",
        "before": "b" * 40,
        "after": sha,
        "created": False,
        "forced": False,
        "head_commit": {"message": f"release: v{version}"},
    }
    Path("event.json").write_text(json.dumps(event))
    for key, value in {
        "EVENT_PATH": "event.json",
        "EVENT_NAME": "push",
        "SHA": sha,
        "REF_NAME": branch,
        "REPOSITORY": "test/example",
    }.items():
        monkeypatch.setenv("GITHUB_" + key, value)
    reads = [sha, '{"version":"1.1.12b4"}', "v1.1.12b4", sha]
    with patch.object(release, "run", side_effect=[*reads, "", ""]) as run:
        release.publish()
        tag, create = [c.args for c in run.call_args_list[-2:]]
        assert tag[:4] == ("gh", "api", "--method", "POST")
        assert f"sha={sha}" in tag and f"ref=refs/tags/v{version}" in tag
        assert create[:4] == ("gh", "release", "create", f"v{version}")
        assert "--verify-tag" in create and "--clobber" not in create
        assert ("--notes" in create) == (branch == "beta")
        assert ("--prerelease" in create) == (branch == "beta")
    with patch.object(
        release, "run", side_effect=[*reads, CalledProcessError(1, "gh")]
    ) as run:
        with pytest.raises(CalledProcessError):
            release.publish()
        assert run.call_count == 5


@pytest.mark.parametrize("prefix", ["", "v"])
def test_marketplace_order(prefix):
    """Check manifest and tag forms, including numeric double-digit betas."""
    versions = ["1.1.12-beta.5", "1.1.12-beta.6", "1.1.12-beta.10", "1.1.12"]
    for old, new in pairwise(versions):
        branch = "main" if new == "1.1.12" else "beta"
        assert release.validate(branch, f"release: v{new}", new, old, [f"v{old}"]) == f"v{new}"
        assert AwesomeVersion(prefix + new) > AwesomeVersion(prefix + old)
        if __version__ == "2026.12.3":
            assert is_newer_version(prefix + new, prefix + old) is True
            assert is_newer_version(prefix + old, prefix + new) is False
    if __version__ == "2026.12.3":
        # The format change requires a one-time manual installation.
        assert is_newer_version(prefix + versions[0], prefix + "1.1.12b4") is False
