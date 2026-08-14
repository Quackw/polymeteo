# PSF Cycle 4 boundary — Dale-style proof

## Verdict

The non-destructive Cycle 4 paper boundary is **PROVEN** for the local package
and the observed server68 canary window.  Profitability is not implied by this
verdict and remains dependent on future official settlements.

## Boundary receipt

- cycle: `cycle4`
- boundary: `2026-08-13T22:01:58.339580+00:00`
- baseline atomic generation: `8155a663-610f-465e-b939-09f5dbb2022b`
- previous cohort: `cycle3_legacy`
- preserved positions: 1,073 active and 2,050 closed
- superseded prospective evaluations: 412
- replay allowed: false
- formula changes: false
- receipt SHA-256 validation: PROVEN

The migration preserved the exact active and closed position payloads, archived
the old pending evaluations, cleared the prospective queue, and did not reopen
any historical case.

## Natural canaries

Two distinct post-boundary atomic generations were processed by the installed
laboratory:

1. `5cc5f697-53dd-4716-bbe0-22f40e7dc150`
2. `670b8dce-67d3-4308-9d2e-64c655d2176b`

Both completed with `Result=success`, `ExecMainStatus=0`, and `NRestarts=0`.
No new paper position was opened during the canary window, so the Cycle 4
position cohort was still empty; this is a truthful zero rather than a missing
observation.  The 3,123 retained positions remain explicitly attributable to
`cycle3_legacy`.

One first activation-triggered run failed while replacing the stable incoming
state file.  The state was retained, the unit was reset, and every subsequent
manual and natural run completed successfully.  The path trigger also proved
that an early read of the preceding generation is followed by a queued pass of
the completed new generation, so the second canary was not lost.

## Data and runtime integrity

- evaluation SQLite integrity: `ok`
- evaluation archive outbox: 0 pending rows
- runtime identity: `PROVEN`, 176/176 entries
- identity manifest: `server68-cycle4-boundary-v1-20260814`
- server68 failed units after canary: 0
- server174 failed units: 0; executor active, no restarts
- server68 disk: 87% used, about 11 GB available
- server68 available memory: about 2.5 GB

The broader topology remains `NO_EVIDENCE` because it intentionally retains a
24-hour historical OOM quarantine and unresolved official-evidence checks.  It
is not a Cycle 4 deployment failure: the new laboratory canaries were successful
with observed memory peaks of roughly 126–148 MB.

## Final readiness audit

The post-activation readiness build at `2026-08-13T22:20:21Z` returned
`TECHNICALLY_READY`, `blockers=[]`, and `cycle4_paper_collection_allowed=true`.
At the end of the audit the laboratory had processed generation
`aebcda67-46dd-4795-a325-da6c76ddb3f8`, had zero pending evaluations and zero
Cycle 4 positions.  Therefore no entry occurred between the activation boundary
and completion of the full readiness audit.

The three current source-authority `BROKEN` rows are historical August 13 cases
(`KORD`, `MMMX`, and `ZGSZ`).  They are candidate-scoped fail-closed decisions
caused by operational/settlement disagreement, not missing Cycle 4 coverage.
They correctly forbid new positive paper entries and must not be made green by
substituting a faster non-settlement source.

Server174's standard health board returned `ok`; the strict Telegram watcher
was disabled with zero selected/sent/failed rows, and the go/no-go board remained
in its evidence-collection state.  Server68's archive service and all critical
Cycle 4 services had successful last results and zero restarts.  The next normal
archive rollover remains scheduled; no early destructive cleanup was required.

## Safety boundary

The receipt, runtime state, and identity audit agree on the following invariant:

- paper/shadow only;
- no live decision influence;
- no orders sent;
- no Telegram send;
- no live or risk change.
