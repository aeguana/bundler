#!/usr/bin/env bash
# Resolve each boost-suite extra by itself against CodeArtifact, for the
# machines' platform. Extras cannot be installed together: apps pin different
# base-package versions.
#
# Usage: check.sh [python-version]   (default: 3.12)
# Needs UV_INDEX_BOOSTINC_USERNAME/PASSWORD (run `get_token` locally).
set -euo pipefail

PYTHON="${1:-3.12}"
PLATFORM="aarch64-unknown-linux-gnu"
out=$(mktemp)
trap 'rm -f "${out}"' EXIT

extras=$(uv run --no-project --python 3.12 python -c \
  'import tomllib; print(*tomllib.load(open("pyproject.toml", "rb"))["project"]["optional-dependencies"])')

status=0
for extra in ${extras}; do
  if uv pip compile --quiet --python-version "${PYTHON}" --python-platform "${PLATFORM}" \
      --index-strategy unsafe-best-match pyproject.toml --extra "${extra}" -o "${out}" 2> "${out}.err"; then
    echo "ok    ${extra}"
  else
    echo "FAIL  ${extra}"
    sed 's/^/      /' "${out}.err"
    status=1
  fi
  rm -f "${out}.err"
done
exit "${status}"
