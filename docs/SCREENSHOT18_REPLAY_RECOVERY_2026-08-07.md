# Screenshot-18 causal replay recovery — 2026-08-07

## Scope

This recovery is paper/shadow only. It did not change live trading, Telegram,
risk, orders, or the monetary formula. All negative and incomplete cases remain
in the result.

## Recovered inputs

The four previously non-reproducible operational-diagnostic cases were traced
to these exact cold archives on server 68:

- `archive/cold/temperature_ladder_books/2026/07/books_2026-07-30.jsonl.gz`
  - SHA-256: `ca9f61b83a3f9a61a0885b5e4b3d15bfb1106f690db267cb311ebf89565bec6a`
- `archive/cold/temperature_ladder_books/2026/07/books_2026-07-31.jsonl.gz`
  - SHA-256: `667e8e9d2191dedec25d03badc9ac1a11d9d164beefe807a6af946697da60a1d`

The cases are `OPKC`, `RCSS`, `RKPK`, and `ZSPD` for 2026-07-31.
Re-exporting both archives produced the same evidence census as the previous
recovery: 340 exported generations, 1,239 retained `NO_EVIDENCE`
generations, and 0 `BROKEN` generations.

The old and current recovery sets are retained separately because the current
exporter has a different generation-grouping contract. Equal counts do not
mean byte-identical snapshots.

Persistent server paths:

- `outputs/screenshot18_recovered_evidence/2026-07-31/legacy_v5`
- `outputs/screenshot18_recovered_evidence/2026-07-31/current_v3`
- `outputs/screenshot18_recovered_evidence/2026-07-31/current_v3_timing.json`
- `outputs/screenshot18_recovered_evidence/2026-07-31/current_v3_replay.json`

The current v3 manifest now records path, size, mtime, and SHA-256 for every
readiness, archive, WU, and model-history input. This closes the missing-input-
provenance gap that made the earlier run hard to reproduce.

## Replay result

The 18 cases now have an explicit three-way classification:

- 5 strict settlement-aligned causal cases: `KATL`, `KLAX`, `KSFO`, `LIMC`,
  and `RJTT`;
- 4 operational-diagnostic-only cases: `OPKC`, `RCSS`, `RKPK`, and `ZSPD`;
- 9 cases with no recoverable causal decision evidence.

The strict current replay contains 234 causal snapshots. The diagnostic replay
contains 340 snapshots. Both retained all cases and produced zero monetary
movements under the current frozen contract. Therefore wins, losses, and PnL
remain `NO_EVIDENCE`; this replay does not prove or disprove profitability.

The current root health artifact is:

- `outputs/screenshot18_causal_replay_v37_source_archive_provenance.json`

`PAPER_EVIDENCE_HEALTH` now reports the same honest result: 5/18 causal input
cases, 18/18 official weather finals, 18/18 official market settlements, and
13/18 causal input gaps. It additionally requires the atomic export manifest
to prove the exact readiness, cold-archive, WU, and optional model-history
inputs. A legacy replay without this link remains `NO_EVIDENCE` rather than
silently becoming reproducible.

Server acceptance for v37 proves:

- export manifest schema `screenshot18_causal_replay_inputs_v3`;
- 2/2 cold archives with SHA-256 identities;
- 2/2 WU snapshots with SHA-256 identities;
- readiness and paper/shadow safety contracts;
- 234 replayed snapshots and the unchanged 5/18 versus 13/18 split.

## Why the remaining 13 cases stay incomplete

The cold ladder archives contain market generations for all 13 cases, but
they do not create weather/model evidence that was never captured in the same
decision generation.  The unresolved evidence counts remain:

- 12 cases without a causal settlement-station source snapshot at decision;
- 12 cases without same-generation weather, model, and four-role books;
- 9 cases without a sufficiently sampled peak profile already available at
  the decision cutoff.

`ZGSZ|2026-07-31` is the narrowest gap.  Server 68 retains exact ZGSZ WU raw
station-day files dated 2026-07-20 through 2026-07-30, and their file mtimes
prove that the raw source history existed before the target day.  However, the
station-specific ZGSZ peak-profile artifact was first generated on 2026-08-05.
The strict auditor therefore continues to reject that profile for the July 31
decision.  The data is valid forward evidence, but it is not evidence of what
the historical system knew.  No retrospective timestamp or synthetic input
was introduced to improve the replay count.

## Runtime identity incident and repair

After the v37 health update, the new health-builder hash was frozen in
`runtime_code_identity_manifest.json` but remained stale in
`runtime_canonical_entrypoints_manifest.json`.  Runtime topology detected the
single mismatch, `PAPER_EVIDENCE_HEALTH` became `BROKEN`, and the outer
freshness guard raised a real alarm instead of reporting a false green state.

Commit `cb15e9c5` synchronizes both manifests and adds a regression test that
requires every overlapping entry to have the same hash.  Server 68 acceptance
after deployment reports 101/101 canonical entrypoint identities matched,
53/53 frozen runtime identities proven, topology 78/78 `PROVEN`, and zero
failed units.  The health result is now `NEEDS_EVIDENCE`, not `BROKEN`: the
remaining deficits are evidence/sample deficits rather than a runtime fault.

## Fahrenheit labels

US market labels such as `88` represent the native `88-89F` range. They are
not inconsistent with an official rounded source value of `89F`. Replay output
now exposes `official_market_bucket_contract` so this representation cannot be
mistaken for a source/market mismatch.

## Acceptance

- Local focused tests: 162 passed for replay, export, timing, health, and
  systemd boundaries after the source-provenance change.
- Exporter hash matches local/server:
  `f886eca1f331caab860aa791a93195d92f11d864b5ab04a814fcdd6b10028bb3`.
- Replay hash matches local/server:
  `3ee28381b7cbf2e35fd52f3e77648eb9c037d9d6a9d414b1cb1932ba2453ce5d`.
- Paper health hash matches its frozen runtime identity:
  `eca8e0a06f770abf090667a8b92c2fa12d63bc3c5c47c24f458deaeca51e4ded`.
- Server 68 retained both recovery generations and rebuilt health.
- Server 174 remained healthy; Telegram stayed disabled.

Profitability is still not accepted. The forward gate still requires the
frozen strategy to be observed over at least three independent local dates and
to produce causally scored official closures without changing the formula.
