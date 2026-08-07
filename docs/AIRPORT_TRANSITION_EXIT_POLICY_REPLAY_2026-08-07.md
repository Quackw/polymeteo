# Airport Transition exit-policy replay — 2026-08-07

## Verdict

`NO_EVIDENCE`. This is a historical, observation-only diagnostic and cannot
promote a paper policy. The frozen acceptance gate remains 20 new official
closures across at least three independent local dates.

## Repairs made

- Market labels are evaluated in the official closeout unit and bucket rule.
  A missing unit is `NO_EVIDENCE`, never silently Celsius.
- Fahrenheit contracts such as KATL 88F, KAUS 100F, and KMIA 88F are no
  longer scored against Celsius labels.
- Policies that do not trigger fall back to official settlement. This prevents
  take-profit from reporting only its successful triggers and dropping losses.
- The primary comparison uses one first monetary exposure per station/date.
- Duplicate opens remain visible as `REOPEN_WITHOUT_CLOSE` but cannot be
  double-counted in the primary cohort.
- Only officially scored dates satisfy the independent-day gate.
- Both JSONL and restore-verified JSONL.GZ journals are accepted.
- Hindsight-best exits are retained only as diagnostics with
  `decision_influence=false`.

## Server-68 replay

Inputs:

- Airport Transition journals for 2026-08-06 and 2026-08-07.
- Official weather closeout passport board.
- Real lifecycle exit quotes already captured in the append-only journal.

Coverage:

- 30 episodes reconstructed.
- 23 primary station/date exposures.
- 19 officially scored exposures.
- One officially scored local date; the 3-day gate is not met.
- One official winner and 18 official losers.

Matched official cohort results after entry costs:

| Policy | Cases | Wins | Losses | PnL |
| --- | ---: | ---: | ---: | ---: |
| Hold to official | 19 | 1 | 18 | -$12.37355810 |
| First executable exit | 19 | 1 | 18 | -$8.77347461 |
| First provisional weather-adverse exit | 19 | 1 | 18 | -$10.84358238 |
| Stop loss 10% | 19 | 0 | 19 | -$8.94269765 |
| Stop loss 25% | 19 | 0 | 19 | -$9.85449865 |
| Take profit 10%, otherwise hold | 19 | 5 | 14 | -$9.23753532 |
| Sell 25%, otherwise hold | 19 | 1 | 18 | -$11.47353973 |

The least bad tested policy was the first executable exit, but it still lost
$8.77. Exit mechanics alone do not repair the cohort; initial position and
degree selection remain the dominant unresolved problem.

## Acceptance and safety

- Focused replay tests: 5 passed.
- Python compilation and diff checks: passed.
- Server and Git script SHA-256:
  `cff18023c31df976bf67cee6f642065a09d1fca75604190e14c2e22f00c05af3`.
- Server report:
  `outputs/airport_transition_exit_policy_replay/latest.json`.
- Server 68 topology: `PROVEN`; failed last runs 0; OOM events in 24h 0.
- Server 174 collector and read-only observers remained active.
- No live, Telegram, risk, or orders changes were made.

## Next gate

Continue the frozen forward collection. Re-run the same matched-cohort report
after at least 20 new official closures across three local dates. Do not alter
the formula or promote an exit policy before that gate.
