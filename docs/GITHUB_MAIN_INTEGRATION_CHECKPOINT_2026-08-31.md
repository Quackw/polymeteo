# GitHub integration checkpoint — 2026-08-31

## Scope

Repository integration only. No SSH, deployment, service operation, server file
change, paper action, model tuning, activation or live/orders/risk/Telegram
operation is part of this task.

- Repair branch base: `195e947d27c71b6d308fda0bfbe5d6f89ff8f08c`.
- GitHub main base: `66fd9766edbfb8f3c3ca147dde305847a8ed99df`.
- Their histories diverged: 266 repair-side commits and 8 main-side commits.
- Integration branch: `codex/github-integration-20260831`.
- Both histories are preserved by a merge, not reset/rebase or force push.

## Merge decisions

1. Combine both sets of explicit JSON allowlist entries in `.gitignore`.
2. Preserve the two curated forensic reports under `docs/control_cases/`;
   main's cleanup of generated `reports/analysis/` must not erase them.
3. Keep deterministic unstamped-quote fixtures in station-card tests.
4. Use the canonical `sources.project_wu_history_confirm` import while keeping
   all event-contract station discovery added by the repair branch.
5. Retain main's domain-package import migration and developer documentation.
   No compatibility-wrapper deletion is deployed to a server by this merge.

## Clean-clone defects found and corrected

The first full test run in the isolated worktree had 18 failures, 6550 passes
and 29 skips. Causes: two missing ignored test contracts and a stale supervisor
hash after the canonical import migration. The value-policy contract was also
missing from a clean clone, despite being referenced by the stabilization
freeze. A clean `git status` had not detected these ignored local dependencies.

The following non-secret files were copied byte-for-byte from the original
worktree, inspected, explicitly allowlisted and added to Git:

| File under config/ | SHA256 |
| --- | --- |
| transition_trading_v2.json | c6800bed69a2b09a8e3ecd58b705628894860605b583aa49b0e1cbf4953ee141 |
| transition_v2_value_policy_v1.json | e7ccc9918ce97b7e2b97d7e3ce8af2cfb57f229bfb8679690ebbb66b83ee0d30 |
| settlement_source_identity_47_markets_v1.json | 07f1a713ed11570793e38528b365725f4027369cd0757acd8d842b934dd11be2 |

All 20 protected model/economy artifacts and the stabilization contract are
byte-identical to the pre-integration worktree. These restored defaults are not
server configuration updates or a new activation.

The integration candidate's affected source hashes and their containing
manifests were updated after inspecting the import/package changes. These are
candidate-code hashes, NOT claims that the servers run this revision.

Eight previously uncataloged operational scripts now have explicit ownership,
purpose and execution-safety rows. No existing guard was weakened or skipped.

## Automated checks

- Developer quality workflow retained with read-only GitHub permissions.
- Runs on pull requests, main, and the integration branch; executes the full
  developer gate and full pytest suite with declared development dependencies.
- No deployment, SSH or repository secrets are used by the workflow.
- Regression checks cover full-suite CI, tracked offline contracts and all
  20 frozen artifacts in a clean clone.
- Local quick developer gate: passed (40 tests before the three added guards).
- Final full local developer gate: passed; **6571 passed, 29 skipped**, ten
  pre-existing datetime deprecation warnings; pytest completed in 64.22 seconds.
- GitHub checks: pending at checkpoint preparation; consult the PR checks and
  completion record before merging. Skips are not counted as exercised proof.

## Explicit limitations and runtime orientation

This is NOT a deployment-ready whole-fleet closure claim. The broader canonical
manifest already referenced 200 absent paths in the original worktree; they
remain absent in the integration worktree. They were not deleted by this merge,
invented, or dropped from the manifest to obtain a green result. Their runtime
or historical ownership needs a separate bounded audit before using this tree
for a whole-fleet release. Older pre-existing manifest hash discrepancies are
also not silently certified by this repository integration.

Last recorded Server68 release remains
`20260830T2218Z_shadow_retry_attempt_v1`, with code checkpoint `e3061e6b` and
deployment report `docs/SHADOW_RETRY_ATTEMPT_DELIVERY_V1_2026-08-31.md`.
No fresh server/runtime claim is made here. Natural retry evidence was pending
in that report; merging GitHub does not close it or prove profit.

Do not delete old branches or issue a runtime rollout as part of this task.
Future work should start from the integrated main after its PR is merged, and
read this checkpoint together with `docs/HANDOFF_CURRENT.md`.
