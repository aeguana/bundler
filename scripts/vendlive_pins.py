#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["packaging"]
# ///
"""Print `<vendlive package> <version>` for each app pin in a pyproject.toml.

The vendlive names come from [tool.boost-suite.apps].<extra>.vendlive. Extras
without vendlive names (such as core) are not printed.

Usage: vendlive_pins.py [pyproject.toml | -]
"""

import sys
import tomllib

from packaging.requirements import Requirement


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "pyproject.toml"
    text = sys.stdin.read() if path == "-" else open(path).read()
    if not text.strip():
        return
    config = tomllib.loads(text)
    extras = config["project"]["optional-dependencies"]
    for extra, app in config["tool"]["boost-suite"]["apps"].items():
        for spec in extras.get(extra, []):
            pins = [s.version for s in Requirement(spec).specifier if s.operator == "=="]
            for name in app.get("vendlive", []) if pins else []:
                print(name, pins[0])


if __name__ == "__main__":
    main()
