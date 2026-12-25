"""Publish only an explicitly requested, checked commit. Never edit a release."""

import json
import os
import re
import subprocess
from pathlib import Path

MANIFEST = "custom_components/neoom/manifest.json"
VERSION = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-beta\.([1-9]\d*))?", re.ASCII
)


def historical_version(version):
    """Compare old bN tags in the same sequence without allowing new bN releases."""
    return re.sub(r"^([0-9]+\.[0-9]+\.[0-9]+)b([1-9][0-9]*)$", r"\1-beta.\2", version)


def version_key(version):
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError("Invalid release version")
    major, minor, patch, beta = match.groups()
    return int(major), int(minor), int(patch), beta is None, int(beta or 0)


def validate(branch, message, version, previous, tags):
    key = version_key(version)
    if branch not in ("main", "beta") or (branch == "main") != key[3]:
        raise ValueError("Wrong channel")
    tag = f"v{version}"
    if message.strip() != f"release: {tag}":
        raise ValueError("Missing explicit release request")
    if key <= version_key(historical_version(previous)):
        raise ValueError("Manifest version must increase")
    for existing in tags:
        number = historical_version(existing.removeprefix("v"))
        if VERSION.fullmatch(number) and version_key(number) >= key:
            raise ValueError("Tag already exists or version is outdated")
    return tag


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def publish():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    branch = os.environ["GITHUB_REF_NAME"]
    sha = os.environ["GITHUB_SHA"]
    if (
        os.environ["GITHUB_EVENT_NAME"] != "push"
        or event["ref"] != f"refs/heads/{branch}"
        or event["after"] != sha
        or run("git", "rev-parse", "HEAD") != sha
        or event["created"]
        or event["forced"]
    ):
        raise ValueError("Expected a regular branch push at the checked commit")
    version = json.loads(Path(MANIFEST).read_text())["version"]
    previous = json.loads(run("git", "show", f"{event['before']}:{MANIFEST}"))[
        "version"
    ]
    tags = run("git", "tag", "--list").splitlines()
    tag = validate(branch, event["head_commit"]["message"], version, previous, tags)
    repo = "repos/" + os.environ["GITHUB_REPOSITORY"]
    if run("gh", "api", f"{repo}/git/ref/heads/{branch}", "--jq", ".object.sha") != sha:
        raise ValueError("Branch moved during checks")
    # Create-only endpoint also rejects a tag created after checkout.
    run(
        "gh",
        "api",
        "--method",
        "POST",
        f"{repo}/git/refs",
        "-f",
        f"ref=refs/tags/{tag}",
        "-f",
        f"sha={sha}",
    )
    flags = ["--prerelease", "--latest=false"] if branch == "beta" else []
    if tag == "v1.1.12-beta.5":
        flags.extend([
            "--notes",
            "Wechsel von b4 oder älteren b-Betas: v1.1.12-beta.5 einmalig im Marketplace "
            "explizit auswählen und installieren. Danach Home Assistant neu starten. "
            "Nur das Versionsformat ändert sich gegenüber b4. "
            "Für die Rückkehr v1.1.12b4 manuell auswählen.",
        ])
    run(
        "gh",
        "release",
        "create",
        tag,
        "--verify-tag",
        "--target",
        sha,
        "--generate-notes",
        *flags,
        "neoom.zip",
    )


if __name__ == "__main__":
    publish()
