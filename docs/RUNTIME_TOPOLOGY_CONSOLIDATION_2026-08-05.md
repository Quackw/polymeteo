# Runtime topology consolidation — 2026-08-05

## Scope

This repair is limited to paper/shadow runtime ownership and health evidence.
It does not change live trading, risk, orders, Telegram delivery, or any model
formula.

## Fresh server-68 map

- active Polymeteo/weather timers: `79`;
- source collectors: `14`;
- observers and research boards: `45`;
- paper state writers: `11`;
- accountants/settlement writers: `7`;
- archive jobs: `1`;
- exact shared write targets: `0`;
- units with real external side effects enabled: `0`;
- paper writers included in the versioned master ledger: `4`;
- isolated counterfactual paper writers: `7`.

The four master-ledger lanes are frozen v9, quarantined v10, frozen v11, and
the quarantined Airport Degree Transition candidate. Cross-version PnL is not
additive. The remaining seven state writers are explicitly labelled isolated
counterfactuals and must not be presented as the canonical project PnL.

## Repairs completed

1. `work/audit_runtime_topology.py` now reads the actual active systemd map,
   classifies every unit as SOURCE / OBSERVER / EXECUTOR / ACCOUNTANT /
   ARCHIVE, extracts owned write targets, and reports unknown roles as
   `NO_EVIDENCE`.
2. The audit distinguishes a state consumed as input from a state owned as an
   output. This prevents the official closeout collector from being reported
   as a false second writer of Airport Transition state.
3. Exact write-target collisions and enabled live/Telegram/auto-bot
   environments are `BROKEN`, never green.
4. The daily `PAPER_EVIDENCE_HEALTH` service runs the topology audit first and
   exposes its result as `runtime_topology_ownership`.
5. The health service no longer waits behind long-running strategy services.
   It reads the most recent artifacts immediately and uses `NO_EVIDENCE` for
   incomplete proof.
6. WeatherBuck v2 service/timer are now canonical Git files. Its rebuild
   interval changes from five to fifteen minutes. The five-minute source book
   capture remains unchanged and its retained journals are still read, so this
   reduces repeated computation without dropping source observations or
   changing decisions.

## Remaining honest gaps

- `weather-b04b-prospective.service` is an active server-only July research
  entrypoint and has no canonical Git owner.
- `polymeteo-resource-growth-radar.service` runs from the external executor
  tree rather than the canonical server-68 tree.
- `weather-flip-paper-shadow.service` reached about `955 MB` memory peak and
  owns an approximately `840 MB` journal.
- `weather-temperature-ladder-radar.service` reached `700 MB` memory peak.
- WeatherBuck v2 reached its existing `500 MB` memory ceiling. Its limit was
  not increased.

These are visible resource/provenance warnings, not proof of a model defect.
No additional timer should be disabled until its observations are proven to
be covered by a retained replacement or explicitly archived as a completed
experiment.

## Second-stage consolidation

- The B04b prospective job is an already scored paper-research experiment, not
  a source collector. Its retained scorecard contains 29 proven cases across
  16 stations and 11 days: pair PnL `-$15.323853`, direct-YES PnL
  `-$6.14104`. Disabling only its daily replay timer loses no weather or book
  observations; the scorecard and underlying ladder journals remain retained.
- The external resource-growth radar is a legitimate read-only observer. Its
  exact entrypoint hash and external ownership are now a versioned topology
  contract. A changed or missing external file becomes `NO_EVIDENCE`, never a
  silent green status.
- Finished flip-paper money cards now leave the hot JSON state for deterministic
  `flip_paper_money_archive/*.jsonl` batches. Aggregate counts and PnL remain in
  the hot state, while `FLIP_PAPER_LEARNING_POSITIONS.json` retains the compact
  per-position learning history.
- A canary on the real 115,214,810-byte paper state retained 75 active positions,
  archived 5,266 inactive cards, reduced the hot state to 34,543,203 bytes, and
  preserved all checked accounting values exactly.
