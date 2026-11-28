# Downstream tests for base-package

Nov 28, 2026

Every base-package build runs two test layers before it is released. Layer 1 is a system test of real vendcore and vend_manager_v2, with base-package simulators in place of the device apps. Layer 2 runs each app's own tests against the new base-package. One table on the base_package PR shows all results.

## Why

Today a base-package release is tested only by base_package's own suite. Each app pins `base-package` exactly (for example mdb pins 8.37.0, vend_manager_v2 pins 8.40.5). So a new base-package reaches a machine only when an app owner bumps the pin and finds out, maybe weeks later, that something broke.

The highest-risk part is the message flow between vendcore, vend_manager_v2 and the device apps. Every device app speaks to vend_manager_v2 through base-package. base-package already has simulators for that side: `simulators.vendcore`, `simulators.vendmanager_v2`, `simulators.payment_device`, `simulators.async_payment`, `simulators.camera_manager`, and HTTP-controlled vending machine and locker simulators. They ship in the base-package wheel.

## At a glance

```mermaid
flowchart TD
    pr[base_package PR push] --> dev[Dev build, CodeArtifact] --> compat[bundler compat workflow]
    compat --> L1
    compat --> L2

    subgraph L1 [Layer 1: system test, one container]
        vendcore["vendcore<br/>real, boost-suite[core]"] <--> vm2["vend_manager_v2<br/>real, new base-package"]
        vm2 --> pay[Payment sim]
        vm2 --> disp[Dispense sim]
        vm2 --> cam[Camera sim]
    end

    subgraph L2 [Layer 2: each app's tests, default branch, new base-package]
        mdb[mdb test job]
        vmt[vend_manager_v2 test job]
        other[nayax_emv and other apps]
    end

    L1 --> comment[One PR comment: a row per app, both layers]
    L2 --> comment
```

Layer 1 tests the shared flow with real vendcore and vend_manager_v2. Layer 2 tests each app's own code. Both report to the same PR.

## Layer 1: system test

The system test starts real vendcore and real vend_manager_v2, and puts base-package simulators in place of the device apps. It is the main test, because it checks the flow that all apps share.

| Process | Comes from | base-package |
| --- | --- | --- |
| vendcore | `boost-suite[core]` (digitalvendcore) | not used |
| vend_manager_v2 | `boost-suite[vend-manager-v2]` | the version under test |
| Payment devices | `simulators.payment_device`, `simulators.async_payment` | the version under test |
| Dispense devices | `simulators.dispense.vending_machine`, `simulators.dispense.locker` | the version under test |
| Cameras | `simulators.camera_manager` | the version under test |

All processes run in one container, each in its own virtual environment, as on a machine. They must share a host because the simulators listen on localhost jot sockets.

The scenarios are pytest tests. They start a session through vendcore and control the devices through the simulators' HTTP API and request queues. The first set:

- Cashless vend: select, pre-auth, dispense, commit.
- Failed dispense: the payment is cancelled or refunded.
- Customer cancel and payment timeout during a session.
- Payment failure with two payment devices.
- A device active error disables the machine; clearing it enables the machine again.
- Locker: the door stays open past its timeout.

The suite lives in bundler, in `integration/`, because bundler owns the vendcore and vend_manager_v2 pins. Two things run it:

- base_package CI, with the new base-package version.
- The bundler pilot, with the boost-suite pins. This replaces the placeholder `scripts/integration_tests.sh`.

If real vendcore cannot run in a CI container, the first version uses `simulators.vendcore` and adds real vendcore later.

## Layer 2: each app's own tests

Each app runs its existing test job in its own CircleCI project, with the new base-package installed over its lock file. This catches what the simulators do not cover: each app's own use of base-package.

- **What is tested:** the app's default branch, not its released version. Pins are exact, so the question is "can this app move to the new base-package?"
- **Which apps:** the apps in bundler's `[tool.boost-suite.apps]` whose latest wheel depends on base-package. jofemar and evis-frame do not, so they are skipped.
- **Change in each app:** a pipeline parameter `base-package-version` (default empty). When it is set, a `compat` workflow runs only the test job, with no lint, build or upload.
- **Install step:** one script, `override-base-package <version>`, in the shared `packages/testing` image. It finds the build tool (uv, Poetry or pip) and installs the given base-package over the app's locked one.
    - **Today:** most apps pin base-package as a git URL in source (for example `base-package @ git+ssh://…@8.37.0`). The build rewrites it to `base-package==8.37.0` in the wheel. So the script installs into the environment after the sync and does not edit `pyproject.toml`.
    - **Target:** all apps declare `base-package==<version>` from CodeArtifact. The script then re-resolves with the build tool, for example `uv add base-package==<version>` or `poetry add base-package==<version>`, in the CI copy of the repo. This also checks that the app's other dependencies accept the new base-package, which the install-over step does not.
- **Start:** the CircleCI API v2 call `POST /project/gh/aeguana/<repo>/pipeline`, with `{"branch": "main", "parameters": {"base-package-version": "<version>"}}`.
- **Baseline:** if the app's last pipeline on main had already failed, the result shows "failing before" so the failure is not put on base-package.

## Triggers and reporting

The tests run on each push to a base_package PR, so problems show before the release tag.

1. base_package CI already uploads a dev build of each branch to CodeArtifact (`upload-dev`).
2. A new job, `downstream`, runs after `upload-dev`. It starts the bundler workflow `base-package-compat.yml` with the dev version.
3. That workflow runs Layer 1 and starts the Layer 2 pipelines at the same time. It waits for them through the CircleCI API.
4. It writes one comment on the base_package PR and updates it on each push. The comment has one row per app: system test, unit tests, a link to the run.
5. At first the result is advisory. When it is stable, it becomes a required check before `upload-release`.
6. On a release tag the same run uses the release version. Later, a pass can open a bump PR in each app.

The bundler pilot also runs Layer 1 with the boost-suite pins before the staging deploy.

Secrets: a CircleCI API token in bundler, and a GitHub token in the base_package CircleCI context that can start the bundler workflow and comment on PRs.

## Rollout

1. **System test rig.** Build `integration/` in bundler with vend_manager_v2, vendcore and the simulators. Run it from the pilot.
2. **Connect base_package.** Add the `downstream` job and the PR comment. Results are advisory.
3. **Per-app tests, first apps.** Add `override-base-package` to the testing image. Add the `compat` workflow to mdb, vend_manager_v2 and nayax_emv (all use uv).
4. **Per-app tests, all apps.** Add the remaining apps, including the Poetry and setup.py ones (sandenvendo, thermometer_rs232).
    - As each app moves from the git-URL pin to `base-package==<version>`, switch it to the re-resolve install. When all apps have moved, remove the install-over path.
5. **Make it a gate.** Make the check required before `upload-release`. Open bump PRs in the apps automatically after a release.

## Open questions

- Can digitalvendcore run without a screen or hardware in a Linux container? What does it need (database, config)?
- Which apps do the simulators not stand in for well enough (for example vision or age verification)?
- Which Python versions should Layer 2 use? The full 3.10 to 3.14 matrix costs 5 times as much as the version on the machines.
- Who must act when an app fails: the base_package author or the app owner?
