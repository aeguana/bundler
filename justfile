set dotenv-load := true

# Run the QA placeholders, then update the staging templates (asks first)
qa:
    ./scripts/hil_test.sh
    ./scripts/integration_tests.sh
    ./scripts/deploy.sh

# List the update-deployment-template calls deploy would make, without running them
plan-template:
    ./scripts/deploy.sh staging --dry-run

# Pin one app's extra by hand, e.g. `just bump mdb 1.30.3`
bump package version:
    sed -i.bak -E 's|"({{package}})==[^";]+|"\1=={{version}}|' pyproject.toml && rm pyproject.toml.bak
    @grep -E '"{{package}}==' pyproject.toml

# Move every extra to its latest CodeArtifact release and write the notes, no git
roundup:
    ./scripts/roundup.py --notes /dev/stdout

# Show what roundup would change, without writing files
plan-roundup:
    ./scripts/roundup.py --dry-run

# Check that each extra resolves against CodeArtifact
check python="3.12":
    ./scripts/check.sh {{python}}

# Build the boost-suite wheel and sdist into dist/
build:
    uv build

# Run the pilot GitHub Action: roundup PR, QA tests, gated staging deploy (needs gh)
pilot:
    gh workflow run pilot.yml --ref main
    @echo "Started. Approve the staging deploy at https://github.com/aeguana/bundler/actions/workflows/pilot.yml"

_default:
    @just --list
