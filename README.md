# bundler

Builds `boost-suite`, one Python meta package for every Boost application.
Each application is an optional extra. The extra pins one release from
CodeArtifact:

```sh
pip install "boost-suite[mdb]"          # only mdb, at the suite's pinned version
uv pip install "boost-suite[nayax-emv]"
```

Install one application per environment. Applications pin different
`base-package` versions, so most extras cannot be installed together.

`pyproject.toml` holds the pins in `[project.optional-dependencies]`. The
bundler config is in `[tool.boost-suite]`:

- `codeartifact`: the domain and repository that holds the packages.
- `apps.<extra>`: the GitHub `repo` that supplies the release notes, an
  optional `changelog` file name (default `CHANGELOG.yaml`), the `vendlive`
  package names for the deploy, and `manual = true` for pins that roundup must
  not move.

The suite uses CalVer: `2026.11.28`, then `2026.11.28.1` for a second release
on the same day.

# Pilot notes

Roundup writes one file per pilot to `pilot-notes/<version>.md`. The same text
goes into the pilot PR and the GitHub release. It has a summary, then each
updated app with one line per new version: the `Reason` from the app's
`CHANGELOG.yaml` (or the first line of `Description`), its tickets, and a flag
if manual configuration is required.

The notes use only plain lines and `-` bullets, with no tables or headings, so
you can paste the same text into Slack, Confluence or a GitHub comment.

```text
boost-suite 2026.11.25 · pilot Wednesday 25 November 2026

7 apps updated, 9 new versions: vend-manager-v2, xy-cooler, jofemar, sanwo-relay, mdb, payter-psp, wallee

Manual configuration: none

vend-manager-v2 1.23.1 → 1.23.3
- 1.23.3 More resilient settings (PACK-2038)
- 1.23.2 Handle nullable device number in send_error_to_vendlive (PACK-2052)

xy-cooler 0.7.0 → 0.7.1
- 0.7.1 Update the configurable ITEM_COLLECTION_TIMEOUT from 30 * n to a fixed 90 seconds
...
```

`pilot-notes/backtest/` holds example notes replayed from CodeArtifact data
for June to November 2026, on the same Tuesday 14:30 schedule. Those pilots
did not happen.

# Adding an application

1. Make sure the application publishes wheels to CodeArtifact.
2. Add an extra: `my-app = ["my-app==1.0.0"]`.
3. Add `my-app = { repo = "aeguana/my_app", vendlive = ["my_app"] }` to
   `[tool.boost-suite.apps]`.
4. Run `just check`.

# Pilot (staging)

The `pilot` action runs every second Tuesday at 14:30 Europe/London, from
1 December 2026. `just pilot` (or Run workflow on the Actions tab) starts it
by hand:

1. `update-pins` runs `scripts/roundup.py`. It moves each extra to the latest
   non-pre-release version on CodeArtifact, sets the suite version and writes
   `pilot-notes/<version>.md`. `scripts/check.sh` then resolves each extra. The job
   opens a `pilot/staging` PR.
2. `run-HIL-test` and `integration-tests` run against that branch.
3. `deploy-staging` waits for a reviewer to approve the `staging` environment.
   It then runs boost-devops' `update-deployment-template` for each vendlive
   package whose pin differs from `main`, against the templates in
   `deployment_templates.yaml`.
4. Merge the PR. The `release` action builds `boost-suite`, publishes it to
   CodeArtifact and makes a GitHub release with the notes.

Pins on a dev or local build (e.g. `2.8.56.dev12+abc1234`) are treated as set
by hand. Roundup leaves them alone.

## Local commands

Run `get_token` first, for the CodeArtifact credentials.

| Command | Does |
|---|---|
| `just plan-roundup` | Show the pin changes and notes, write nothing |
| `just roundup` | Bump the pins and write `pilot-notes/<version>.md`, no git |
| `just bump mdb 1.30.3` | Pin one app by hand |
| `just check` | Resolve each extra against CodeArtifact (aarch64 Linux) |
| `just plan-template` | List the vendlive template updates the deploy would make |
| `just build` | Build the suite into `dist/` |

## One-time repo setup

- Settings > Actions > General: allow GitHub Actions to create pull requests.
- An AWS IAM role that GitHub OIDC can assume for this repo, with
  `codeartifact:GetAuthorizationToken`, `ReadFromRepository`,
  `ListPackageVersions`, `PublishPackageVersion` and `sts:GetServiceBearerToken`.
  Put its ARN in the `CODEARTIFACT_ROLE_ARN` repo variable.
- `CHANGELOG_READ_TOKEN` secret: a GitHub token (fine-grained PAT or GitHub
  App) with read access to the contents of the application repos.
- Settings > Environments: create `staging` and add required reviewers. This
  is the approval gate. Add the `VENDLIVE_API_TOKEN_STAGING` secret to the
  `staging` environment, so it is only released after approval.

## Core packages

The `core` extra pins the PoS (`digitalvendtouchglobal`) and vendcore
(`digitalvendcore`). It is `manual`: a PoS build is tied to the vendcore it
was built with, and the PoS wheel does not declare that dependency. Set both
with `just bump`. `update-deployment-template` does not change core packages,
so the deploy does not send them.

## Vendlive packages not in the suite

These vendlive packages have no CodeArtifact package, so they are not extras:
`mdb_remote_upstream`, `sanwo_boostbox` and `bp`. Two other vendlive names
share an extra's version: `jofemar_jsd_connect_v2` (extra `jofemar`) and
`thermometer_rs232_boostbox` (extra `thermometer-rs232`).

Production is not wired up yet; it will get its own environment and gated job.
