#!/usr/bin/env bash
# Points the vendlive deployment templates in deployment_templates.yaml at the
# app pins in pyproject.toml that differ from main: one boost-devops
# update-deployment-template call per vendlive package. Runs once HIL,
# integration and the manual gate are all green.
#
# Vendlive names come from [tool.boost-suite.apps] (scripts/vendlive_pins.py).
# The core extra is not sent: update-deployment-template only changes a
# template's packages, not its core packages.
#
# Usage: deploy.sh [staging|production] [--dry-run]   (default: staging)
# Needs VENDLIVE_API_TOKEN_<ENV>, uv, and UV_INDEX_BOOSTINC_USERNAME/PASSWORD.
set -euo pipefail

ENVIRONMENT="${1:-staging}"
DRY_RUN="${2:-}"
BOOST_DEVOPS="${BOOST_DEVOPS:-boost-devops==0.10.7}"
INDEX="boostinc=https://boostinc-dev-595687988867.d.codeartifact.eu-west-1.amazonaws.com/pypi/boostinc-dev/simple/"

case "${ENVIRONMENT}" in
  staging) ;;
  production) echo "error: production deploys are not enabled yet" >&2; exit 1 ;;
  *) echo "error: unknown environment '${ENVIRONMENT}'" >&2; exit 1 ;;
esac

git fetch --quiet origin main
# Empty on a main from before boost-suite, so every pin counts as changed.
main_pins=$( (git show FETCH_HEAD:pyproject.toml 2>/dev/null || true) | scripts/vendlive_pins.py - | sort)
changed=$(comm -13 <(echo "${main_pins}") <(scripts/vendlive_pins.py pyproject.toml | sort) | sed '/^$/d')

if [ -z "${changed}" ]; then
  echo "No app pins differ from main; templates left as they are."
  exit 0
fi

# fd 3, so the CLI's confirmation prompt still reads from the terminal.
while read -r name version <&3; do
  if [ "${DRY_RUN}" = "--dry-run" ]; then
    echo "would run: update-deployment-template ${name} ${version} ${ENVIRONMENT}"
  else
    uvx --index "${INDEX}" --from "${BOOST_DEVOPS}" update-deployment-template \
      "${name}" "${version}" "${ENVIRONMENT}" --config deployment_templates.yaml
  fi
done 3<<< "${changed}"
