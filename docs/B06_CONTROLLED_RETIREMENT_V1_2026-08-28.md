# B06 Controlled Retirement V1 — 2026-08-28

## Verdict

`PROVEN` for the scoped retirement: the hourly B06 analysis route is disabled,
its historical B06/WU-only evidence is sealed immutably, Strategy Ledger reads
the sealed receipt without semantic drift, and the stale B11 station-level WU
nomination is replaced by the exact published event source contract.

The wider Server68 health remains `PARTIAL`: two pre-existing failed units are
still present (`weather-hunt-healthcheck.service` and
`weather-missed-opportunity-shadow.service`). No new failed unit was introduced.

## Boundary and release

- Git commit: `fa7d6781` (`retire legacy B06 analysis route safely`)
- Runtime release: `/opt/weather-hunt/releases/20260828T094153Z_b06_retirement_v1`
- Active symlink: `/opt/weather-hunt/new-chat`
- Retirement generation: `B06_LEGACY_RETIREMENT_20260828T093000Z`
- Backup: `/opt/weather-hunt/backups/b06-retirement-v1-20260828T094153Z`

## What changed

1. The old nine-command hourly `b06_route` was replaced by one status-only
   reporter. Missing task dependencies are now rejected before partial route
   execution.
2. 83 historical B06/WU-only source files containing 88 rows were sealed into
   one immutable receipt. Its canonical payload SHA256 is
   `65e76fdf41e8837f4ca19107bfa2fb59654d5c568aebed09370323defbf9073a`.
3. Strategy Ledger now fails closed when the configured receipt is absent or
   changed. It does not reopen the live legacy producers.
4. Settlement source alignment no longer reads B11 provisional WU evidence.
   It reads the published per-event source contract; the 2026-08-28 contract
   produced 51 rows, zero critical identity failures, and ZGGG resolved to NOAA.
5. `weather-b06-source-lag-shadow.timer` is disabled and inactive. A manual
   canary of its service ran only the retirement reporter.

## Proof capsule

| Claim | Direct evidence | Verdict |
|---|---|---|
| Candidate runtime closure | runtime identity audit `467/467 PROVEN` | `PROVEN` |
| Full repository regression | `6390 passed, 29 skipped, 182 subtests passed` | `PROVEN` |
| Ledger migration preserves current meaning | old/new `25 groups`, `154 watches`, identical SHA256 `adbfe654...`, equality `True` | `PROVEN` |
| Legacy evidence is immutable | receipt validates generation, source hashes, row hashes and payload hash; differing overwrite is rejected | `PROVEN` |
| B11 no longer chooses WU for ZGGG | published event contract: `NOAA_WRH`, station `ZGGG`, identity `MATCH`; new audit: provider `NOAA`, critical count `0` | `PROVEN` |
| B06 cannot admit new cases | timer disabled/inactive; status `RETIRED_EVIDENCE_SEALED`; `forward_b06_admissions_allowed=false` | `PROVEN` |
| B06 canary is lightweight | old cycles about `1045–1102 s`, `146–185 CPU s`, `500 MiB` peak; new route `0.7 s` wall | `PROVEN` |
| Trading path unchanged by B06 repair | reporter records `trading_mutations=0`, `historical_pnl_rewritten=false`, `paper_state_changed=false`, `transition_v2_changed=false` | `PROVEN` |
| Whole Server68 health is green | two unrelated pre-existing failed units remain | `PARTIAL` |

## Safety

- No model, probability, exact-bucket, sizing, TP or Transition V2 logic changed.
- No live trading, order, risk or Telegram permission changed.
- No historical PnL was recalculated.
- No existing B06 output was deleted.
- The failed-unit set after deployment is identical to the pre-deployment set.

## Remaining work outside this repair

The two pre-existing health failures require separate diagnosis. They do not
invalidate the B06 retirement, but they prevent describing the complete host as
GREEN.
