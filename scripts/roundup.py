#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["boto3", "packaging", "pyyaml"]
# ///
"""Move each boost-suite extra to its application's latest release on CodeArtifact.

For every extra in [tool.boost-suite.apps] (except manual ones), finds the
newest non-pre-release version on CodeArtifact and bumps the pin in
pyproject.toml. Pins on a dev or local build (e.g. 2.8.56.dev12+abc1234) were
set by hand and are left alone. If anything moved, the suite version is set to
today's CalVer and the release notes are written to --notes and prepended to
CHANGELOG.md.

Release notes: one row per updated application, then one line per new version
with the `Reason` (else the first Description line) from the app's
CHANGELOG.yaml, read with `gh api` from the repo's default branch.

Needs AWS credentials for CodeArtifact and a `gh` login that can read the repos.

Usage: roundup.py [--notes release_notes.md] [--dry-run]
"""

import argparse
import datetime
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import boto3
import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

PYPROJECT = Path("pyproject.toml")
CHANGELOG = Path("CHANGELOG.md")


def version(text):
    try:
        return Version(str(text))
    except InvalidVersion:
        return None


def latest_release(client, ca, package):
    """Newest published non-pre-release version of `package`, or None."""
    found = []
    pages = client.get_paginator("list_package_versions").paginate(
        domain=ca["domain"],
        domainOwner=ca["owner"],
        repository=ca["repository"],
        format="pypi",
        package=canonicalize_name(package),
        status="Published",
    )
    try:
        for page in pages:
            found += [version(v["version"]) for v in page["versions"]]
    except client.exceptions.ResourceNotFoundException:
        return None
    found = [v for v in found if v and not v.is_prerelease and not v.local]
    return max(found) if found else None


def changelog(repo, file):
    """The repo's changelog YAML on its default branch, or {}."""
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/contents/{file}",
         "-H", "Accept: application/vnd.github.raw"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"  {repo}: no {file} ({result.stderr.strip()})", file=sys.stderr)
        return {}
    return yaml.safe_load(result.stdout) or {}


def summary(entry):
    """The entry's Reason, else the first line of its Description."""
    text = entry.get("Reason")
    if not text:
        desc = entry.get("Description") or "No description"
        if isinstance(desc, list):
            desc = desc[0] if desc else "No description"
        text = str(desc).strip().splitlines()[0].lstrip("-* ")
    return " ".join(str(text).split())


def summaries(entries, old, new):
    """One line per changelog version with old < version <= new, newest first."""
    picked = []
    for key, entry in entries.items():
        v = version(key)
        if v and old < v <= new:
            picked.append((v, entry or {}))
    lines = []
    for v, entry in sorted(picked, key=lambda p: p[0], reverse=True):
        line = f"- **{v}** {summary(entry)}"
        tickets = entry.get("Tickets")
        if tickets:
            if isinstance(tickets, list):
                tickets = ", ".join(map(str, tickets))
            line += f" ({tickets})"
        manual = entry.get("Manual configuration required")
        if manual is True or str(manual).lower() == "yes":
            line += " — **manual configuration required**"
        lines.append(line)
    return lines or ["- No CHANGELOG.yaml entries for these versions."]


def next_version(current):
    """Today's CalVer; a .N suffix if `current` is already from today."""
    today = datetime.date.today()
    base = f"{today.year}.{today.month}.{today.day}"
    cur = version(current)
    if cur is None or cur.release[:3] != (today.year, today.month, today.day):
        return base
    n = cur.release[3] if len(cur.release) > 3 else 0
    return f"{base}.{n + 1}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--notes", default="release_notes.md")
    parser.add_argument("--dry-run", action="store_true", help="change no files")
    args = parser.parse_args()

    text = PYPROJECT.read_text()
    config = tomllib.loads(text)
    extras = config["project"]["optional-dependencies"]
    suite = config["tool"]["boost-suite"]
    ca = suite["codeartifact"]
    client = boto3.client("codeartifact", region_name=ca["region"])

    updates = []  # (extra, package, old, new, repo, changelog file)
    status = 0
    for extra, app in suite["apps"].items():
        if app.get("manual"):
            print(f"{extra}: pinned by hand, leaving it")
            continue
        for spec in extras.get(extra, []):
            req = Requirement(spec)
            pins = [s.version for s in req.specifier if s.operator == "=="]
            old = version(pins[0]) if pins else None
            if old is None:
                print(f"error: {extra}: '{spec}' is not an == pin", file=sys.stderr)
                status = 1
                continue
            if old.is_devrelease or old.local:
                print(f"{req.name}: pinned to custom build {old}, leaving it")
                continue
            new = latest_release(client, ca, req.name)
            if new is None:
                print(f"error: {req.name}: no releases on CodeArtifact", file=sys.stderr)
                status = 1
            elif new < old:
                print(f"{req.name}: pinned at {old}, ahead of latest release {new}; leaving it")
            elif new == old:
                print(f"{req.name}: {old} is current")
            else:
                print(f"{req.name}: {old} -> {new}")
                text = text.replace(f'"{spec}"', f'"{req.name}=={new}"', 1)
                updates.append((extra, req.name, old, new, app.get("repo"), app.get("changelog", "CHANGELOG.yaml")))

    if not updates:
        print("Nothing to update.")
        if not args.dry_run:
            Path(args.notes).write_text("")
        return status

    old_suite = config["project"]["version"]
    new_suite = next_version(old_suite)
    text = re.sub(
        r'^version = "[^"]+"', f'version = "{new_suite}"', text, count=1, flags=re.M
    )
    print(f"boost-suite: {old_suite} -> {new_suite}")

    notes = ["## Application updates", "",
             "| Application | Extra | From | To |", "|---|---|---|---|"]
    notes += [f"| {pkg} | `{extra}` | {old} | {new} |"
              for extra, pkg, old, new, _, _ in updates]
    for extra, pkg, old, new, repo, file in updates:
        entries = changelog(repo, file) if repo else {}
        notes += ["", f"### {pkg} {old} → {new}", ""] + summaries(entries, old, new)
    notes = "\n".join(notes) + "\n"

    if args.dry_run:
        print("\n" + notes)
        return status

    PYPROJECT.write_text(text)
    Path(args.notes).write_text(notes)
    previous = CHANGELOG.read_text() if CHANGELOG.exists() else ""
    entry = f"# boost-suite {new_suite}\n\n{notes}"
    CHANGELOG.write_text(f"{entry}\n{previous}" if previous else entry)
    return status


if __name__ == "__main__":
    sys.exit(main())
