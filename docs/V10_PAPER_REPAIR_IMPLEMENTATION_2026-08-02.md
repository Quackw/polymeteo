# V10 paper repair implementation — 2026-08-02

## Status

Implemented locally and installed on server 68 as an observation-only parallel
layer. The WU source snapshot, atomic ladder capture, and v10 board now run on
separate timers. The installed layer does not alter v9 selection, live trading,
Telegram, risk limits, or order handling.

## Implemented

- A source-aligned weather contract separates:
  - Weather Underground current/daily summary for WU-resolved markets;
  - HKO Regional Weather and HKO Daily Extract for Hong Kong;
  - METAR/VHHH aviation context, retained with `decision_influence=false`.
- Every bucket is labelled `below_bucket`, `inside_bucket`, `passed_above`,
  `source_missing`, or `date_mismatch` with local-date and bucket boundaries.
- The capture state retains a same-city/same-date maximum monotonically while
  preserving a lower source revision as a separate observation.
- Current YES, current NO, +1 YES, and +2 YES are compared from one atomic
  capture generation. Missing or non-executable books remain visible.
- Entry, full/partial exit, and replacement economics use real asks, real bids,
  depth, spread, entry/exit fees, and switch proceeds.
- Intent is explicit: `settlement`, `repricing`, `replacement`, or
  `observation`.
- An atomic v10 board can be started outside the repository and records one
  monetary shadow hypothesis per city/date while retaining every alternative.

## Diagnostic replay of the 23 old official cases

The 23 old cases do not contain the new source contract and are tagged
`pre_repair_diagnostic`. They cannot prove the WU/HKO repair causally.

Results after 5% paper fee:

| Hypothesis | Cases | Hold PnL | PnL without largest winner |
|---|---:|---:|---:|
| frozen v9 selected | 23 | -$16.959021 | n/a |
| current NO where available | 13 | -$3.265808 | -$3.810308 |
| first soft blend (market/model/weather) | 23 | -$21.472271 | -$23.072850 |
| market favourite, exactly one share | 23 | +$1.408340 | +$0.800120 |

The first soft blend failed and is explicitly not promotable. The one-share
hypothesis has 17 wins and 6 losses, total stake $15.516, no hard price cutoff,
and a non-zero position in every scored case. It remains forward-unproven and
must not change v9 until new official evidence is collected.

## Verification completed locally

- Full test suite after the final source producer and systemd contracts:
  `4470 passed, 21 skipped, 10 warnings`.
- HKO source-contract replay: `5/5` passed for 7, 27, 30, 31 July and 1 August.
- Screenshot control registry: `16` registered records, no validation errors.
- Targeted source/capture/v10/replacement tests pass.
- Python compilation and `git diff --check` pass.

## Server canary completed

- Git candidate: `55b90507` (`codex/time-to-peak-layer`).
- Server 68 ran two isolated generations:
  - `e5c48e27-2c2f-4241-8a05-8f2f1a6e1487`;
  - `ceaddb18-f985-4900-8064-1ae1858af2b5`.
- Restricted canary scope: KLAX (WU), HKO (HKO/VHHH), NZWN (WU),
  110 books per generation, zero fetch errors.
- Every latest row has one shared generation id and a versioned source
  contract. Three current city/dates have all four roles; two future dates are
  preserved as missing/date-mismatched observations.
- High-water state contains only aligned dates. A canary-found defect that
  seeded a future date from today's WU summary was fixed before acceptance.
- The WU Daily Summary cache is an independent producer. Its old copies were
  stale (68: 29 July; 174: 31 July), so an isolated local-date-aware refresh
  was used for the canary. METAR was not substituted for missing WU truth.
- The same 110-row snapshot produced an identical 5-case/3-selection board
  from `/tmp` on server 174.
- Server 68 and 174 reported zero failed systemd units. Server 68 remained in
  collector safe mode with live trading and every Telegram flag disabled.

## Automatic server chain accepted

- Canonical branch commit: `db624d5b` (`codex/time-to-peak-layer`), pushed to
  `origin`.
- Server 68 keeps its intentionally dirty runtime tree; the repair was copied
  narrowly and the previous capture script was preserved as
  `capture_temperature_ladder_books.py.pre-v10-dbf364b7`.
- The installed capture script hash is
  `e71c817bae19fa0e7ef423e754ea0102a72f48c9f5fbeefa387933ee1adf1b7b`.
- Three consecutive full canonical captures after installation succeeded:
  - `9972edca-6be0-4c20-8478-581efced5d04`: 1760/1760 books, zero errors;
  - `e9e297c2-d9fe-4843-a922-3496503ad6ed`: 1738/1738 books, zero errors;
  - `dadd1d9b-0885-4d70-be74-783a91b5ffac`: 1738/1738 books, zero errors.
- The v10 board consumed the matching generation after each capture and
  preserved every observation. The latest automatic board contains 79 cases,
  1738 observations, and 7 one-position paper selections.
- The current HKO case has all four roles from one generation: current YES,
  current NO, +1 YES, and +2 YES. Its contract records HKO current/running max
  separately from VHHH aviation context, uses `one_decimal_floor`, and keeps
  VHHH at `decision_influence=false`.
- The current HKO observation was 26.0 C with a monotonic HKO running maximum
  of 28.9 C; VHHH was retained separately at 28.0 C with dew point 25.0 C,
  SCT, VCSH, and 9 kt wind. VHHH cannot set or advance the HKO bucket.
- The high-water state contains only seven aligned city/date keys and no future
  3 August seed.
- The automatic WU producer completed two successful installed cycles. The
  fresh 05:18 UTC cycle retained all 44 stations: 6
  `current_day_summary_open` and 38 `row_missing` observations.
- The next full capture consumed that fresh WU source timestamp
  (`2026-08-02T05:18:20Z`), and the automatic v10 board waited for capture
  completion and published the identical `dadd1d9b-...` generation id.
- Server 174 built the exact same 80-case/1760-observation board from the first
  fresh full snapshot in an isolated low-priority `/tmp` run. No installed
  executor file was changed.
- A fresh v9 cycle on server 68 retained its frozen adapter and contract hashes,
  its 28 entries, and its historical PnL. Only the snapshot counters advanced.
- Final server checks showed no failed units. Server 174 health returned `ok`
  after refreshing its lagging go/no-go report; strict Telegram remained
  `selected=0`, `sent=0`, `failed=0`, `enabled=false`.
- Every new artifact reports paper-only safety with zero orders, Telegram sends,
  live changes, or risk changes.

## Control replay after canary

- 13 cases for 31 July were freshly replayed from 25,044 observations and 253
  real tokens.
- Five cases for 30 July were revalidated from the preserved official replay;
  their raw book file had already been compacted away.
- Market coverage remains 18/18. Official settlement remains 17/18 because
  HKO for 31 July is still open/unconfirmed and is not inferred from the chart.

## Remaining acceptance work

- Obtain the missing official HKO 31 July settlement if it is published.
- Collect at least 20 new officially closed source-aligned cases over at least
  three independent days. Old 23 cases remain diagnostic and do not count.

The post-install source-aligned forward cohort is currently `0/20` officially
closed cases and `0/3` independent days. Open 2 August observations do not count
before official settlement.

The code and automatic paper chain are verified. The full stabilization goal is
not complete until the forward cohort is verified.

## Station-specific forward journal and official accounting candidate

The next v10 layer has been implemented locally and is awaiting the server-68
canary described below. It does not change the degree-selection formula. The
formula remains `best_executable_expected_pnl_after_entry_costs`.

- The v10 board now freezes the builder, selection contract, source evidence
  producer, stake, and fee rate in a verifiable version manifest.
- Every alternative retains its exchange identity and the captured bid/ask,
  depth ladders, spread, book hash, timestamp, and capture generation.
- `account_degree_transition_v10_forward.py` creates one immutable monetary
  paper position per `settlement_station|market_date` and preserves all four
  entry alternatives: current YES, current NO, +1 YES, and +2 YES.
- A missing alternative is recorded as `missing_observation` and does not stop
  an otherwise executable selected position. Such a passport is marked
  `partial` and is excluded from the 20-case evidence gate. A captured but
  unexecutable alternative remains a complete observation because its real
  liquidity failure is part of the evidence.
- Later generations append observations but cannot replace the first monetary
  position for the same station and date. A changed board or accountant hash is
  retained as a version-mismatch observation and cannot be mixed into the
  frozen cohort.
- Token results are read only from the existing resolved settlement cache. A
  case is counted as officially settled only after an explicit official/day
  confirmation or a resolved Polymarket event with a close time. The evidence
  basis is written beside the result; no station maximum is fabricated.
- Hold PnL is calculated independently for the selected position and for every
  executable current YES/current NO/+1 YES/+2 YES counterfactual.
- The append-only JSONL journal records complete position-open and settlement
  events plus one compact observation event per capture generation. State and
  reports are written atomically.
- The service has no network, is resource-bounded, and can write only to the
  v10 forward output directory. Its safety contract explicitly reports no
  orders, Telegram sends, live changes, risk changes, or decision influence.

Local candidate verification: 23 targeted tests passed, Python compilation
passed, and `git diff --check` passed. A fresh 68 snapshot produced 18
station/date positions: 15 complete passports and three partial passports for
actually missing upper markets. HKO was keyed by `HKO`, not VHHH, and retained
VHHH only inside its non-decision aviation context. No current 2 August case
was officially settled, so the new frozen cohort remained `0/20` and `0/3`.

The station-specific accounting candidate is not accepted until the full local
suite, commit/push, server-68 canary, an automatic subsequent cycle, and the
isolated server-174 compatibility check all succeed.
