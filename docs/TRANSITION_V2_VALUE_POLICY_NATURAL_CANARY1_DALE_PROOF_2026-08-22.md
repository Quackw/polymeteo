# Transition V2 value policy + natural Canary 1 — Dale Proof

## Claim

Freeze an explicit, non-economic value policy, make heating evidence causal,
deploy an isolated natural Canary 1 collector on Server68, and close Canary 1
only after a new post-boundary event completes every required stage without
trading mutations.

## Verified scope

Local package at HEAD `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`
plus the separately installed Server68 observer and corrected forward boundary
`2026-08-22T18:38:57Z`.

## Verdict: PARTIAL

### Atomic claims

- `PROVEN` — value policy is explicit and frozen. The only threshold is strict
  positive net value after causal executable VWAP and versioned fee per share.
  It is not fitted to Warsaw or other winners.
- `PROVEN` — FULL_CONTROL and SIMPLIFIED_SHADOW receive separate value rows;
  models are not summed and `economic_action=NONE`.
- `PROVEN` — an asserted string alone cannot prove heating. The row must carry
  a proven physical running-max advance for the same dataset row, reached event
  and generation.
- `PROVEN` — venue minimum is now mandatory before the internal `$1 OR 6`
  safety rule. If the `$1` probe is subminimum, the same causal ask ladder is
  consumed to the smallest valid integer size; no later book is fetched.
- `PROVEN` — local feature regression scope passed `21/21`; final feature and
  runtime-manifest scope passed `67/67`; the full repository passed `6052`,
  with `29` skips and `180` subtests.
- `PROVEN` — the new Server68 one-shot ended `Result=success`; its path and
  timer are active. Its first report has `trading_mutations=0`,
  `economic_actions=0`, and all trading permissions false.
- `PROVEN` — final Server68 runtime identity is internally closed:
  `119/119` active canonical entrypoints and `214/214` frozen code identities
  match, with zero failed units.
- `UNPROVEN` — natural Canary 1. At `2026-08-22T18:46:02Z` there were no paired
  shadow receipts after the corrected boundary, so the current-schema report
  correctly says `WAITING_NATURAL_EVENT`, `proven_card_count=0`.

## Primary signal

Server report:
`/opt/weather-hunt/state/server68/outputs/transition_v2_canary1_observer_v1/latest.json`.
It names the exact corrected boundary, zero eligible post-boundary receipts,
zero current-schema cards and zero mutations. Superseded v1 rows remain in the
append-only journal but are explicitly excluded from the current proof.

## Supporting evidence

- Frozen contracts:
  `config/transition_v2_value_policy_v1.json` and
  `config/transition_v2_canary1_forward_boundary_v1.json`.
- Owning code:
  `core/transition_weather_decision_v2.py`,
  `core/transition_canary_readiness_v2.py`, and
  `work/run_transition_canary1_observer_v1.py`.
- Resource bounds: `CPUQuota=20%`, `MemoryMax=192M`, `NoNewPrivileges=true`.
- Server health after installation: root disk 83%, about 2926 MB available
  RAM, 57 MB swap used, zero failed units.

## Contradictions and failed checks

- Initial one-shot failed because the declared execution observation contract
  had not been copied to Server68. The missing dependency was installed and the
  next one-shot completed successfully. This failure is retained here rather
  than hidden.
- The first v1 card was a direct contradiction: `3.448` shares were called
  executable while its own book said venue minimum `5`. It is not proof. The
  card schema was advanced to v2, the predicate was repaired, and a new
  boundary was established; the original append-only row was preserved.
- A stale local whole-manifest copy briefly produced runtime identity
  contradictions. Server manifests were restored from the narrow backup and
  reconciled from fresh measurements. Final topology and code-identity audits
  are both `PROVEN`; this transient failure is retained as evidence.
- No runtime event exists yet that can prove the full natural chain.

## Coverage boundary

Tests prove the contract and its negative paths. Runtime proves installation,
separation and safe waiting. Neither proves a natural end-to-end Canary 1 or
future profitability. No Transition V2 activation was performed.

## Next decisive check

Wait for the first new reached event after `2026-08-22T18:38:57Z` and require a
single `PROVEN` card with matching station/date/generation/token through source,
heating, P(next), exact causal book, execution, fee and value.
