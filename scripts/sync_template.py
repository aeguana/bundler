#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["boost-devops==0.10.7"]
#
# [[tool.uv.index]]
# name = "boostinc"
# url = "https://boostinc-dev-595687988867.d.codeartifact.eu-west-1.amazonaws.com/pypi/boostinc-dev/simple/"
# ///
"""Point each vendlive deployment template in deployment_templates.yaml at the
app versions pinned in pyproject.toml (vendlive names from
[tool.boost-suite.apps]).

Only packages the template already references are changed; pins the template
does not use are listed and skipped. Every new version is looked up
before anything is written, so a version missing from vendlive fails the run
without a partial update.

Needs VENDLIVE_API_TOKEN_<ENV>. Asks before writing unless CI is set.

Usage: sync_template.py <staging|production> [--dry-run]
"""

import argparse
import subprocess
import sys
from pathlib import Path

from boost_devops.vendlive.client import (
    HTTPMethods,
    confirm_action,
    get_deployment_env_token,
    request_from_vendlive,
)
from boost_devops.vendlive.deployment_templates.update_template import (
    find_package_id,
    get_template_from_ref,
    load_templates_config,
)
from packaging.utils import canonicalize_name

VENDLIVE_PINS = Path(__file__).with_name("vendlive_pins.py")


def read_pins(path):
    """{canonical vendlive name: (name, version)}; nayax-emv matches nayax_emv."""
    out = subprocess.run(
        [str(VENDLIVE_PINS), path], check=True, capture_output=True, text=True
    ).stdout
    return {
        canonicalize_name(name): (name, ver)
        for name, ver in (line.split() for line in out.splitlines())
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("deployment_env", help="staging or production")
    parser.add_argument("--config", default="deployment_templates.yaml")
    parser.add_argument("--pyproject", default="pyproject.toml")
    parser.add_argument("--dry-run", action="store_true", help="show changes only")
    args = parser.parse_args()

    env, token = get_deployment_env_token(args.deployment_env)
    pins = read_pins(args.pyproject)
    plans = []
    missing = []

    for ref in load_templates_config(Path(args.config)).values():
        template = get_template_from_ref(token, ref, env)
        print(f"\n{template.name} (id {template.id}, {env.value})")
        ids, changes, used = [], [], set()
        for pkg in template.packages:
            key = canonicalize_name(pkg.name)
            used.add(key)
            want = pins.get(key, (None, None))[1]
            if want is None or pkg.version == want:
                ids.append(pkg.id)
                print(f"  {pkg.name:<30} {pkg.version or 'latest'}")
                continue
            try:
                ids.append(find_package_id(token, pkg.name, want, env))
            except LookupError:
                missing.append(f"{pkg.name} {want}")
                continue
            changes.append(pkg.name)
            print(f"  {pkg.name:<30} {pkg.version or 'latest'} -> {want}")
        unused = sorted(name for key, (name, _) in pins.items() if key not in used)
        if unused:
            print(f"  not in template, skipped: {', '.join(unused)}")
        plans.append((template, ids, changes))

    if missing:
        sys.exit(f"\nerror: not found on vendlive {env.value}: {', '.join(missing)}")

    todo = [p for p in plans if p[2]]
    if not todo:
        print("\nTemplates already match pyproject.toml.")
        return
    if args.dry_run:
        print("\nDry run: nothing written.")
        return

    names = ", ".join(t.name for t, _, _ in todo)
    confirm_action(f"Update {names} on vendlive {env.value.upper()}?")
    for template, ids, changes in todo:
        request_from_vendlive(
            HTTPMethods.PATCH,
            f"/deployment-project-templates/{template.id}/",
            token,
            env,
            {"packagesIds": ids},
        )
        print(f"Updated {template.name}: {', '.join(changes)}")


if __name__ == "__main__":
    main()
