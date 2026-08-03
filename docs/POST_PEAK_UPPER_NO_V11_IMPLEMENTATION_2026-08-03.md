# Post-peak upper-NO v11 shadow implementation — 2026-08-03

## Decision boundary

This is a separately versioned paper-only hypothesis. It does not modify the
rejected v10 selector, live trading, Telegram, risk, or orders. Every weather
and market observation remains visible even when the v11 evidence passport is
incomplete.

## Hypothesis

The July 4 KLAX case suggests a narrow pattern worth testing, not a proven
strategy: after the airport's ordinary peak window, when the official station
maximum remains in the current bucket and cooling is causally confirmed, buy
NO on the first higher bucket if a synchronous two-sided book makes a fixed
$1 paper entry and exit measurable.

The degree is selected before price is inspected. Cheap asks do not rank
degrees and do not increase position size.

## Implemented contract

- `core/post_peak_upper_no_v11.py`:
  - retains current YES, current NO, +1 YES, +2 YES, and the newly required
    +1 NO;
  - requires one atomic capture generation;
  - uses the station-specific running daily maximum and bucket rule;
  - requires the repaired, confirmed HKO source-day epoch before an HKO
    observation can enter the monetary paper lane;
  - requires a cutoff-safe peak-timing observation, an after-window phase,
    and `COOLING_STARTED` without an active reheating extension;
  - records every incomplete reason instead of dropping the case;
  - walks actual asks for the fixed $1 entry and actual bids for an immediate
    exit observation;
  - records depth, spread, entry and exit fees, break-even probability, and
    settlement-win payoff;
  - never uses market or unfitted model probability to choose the degree.
- `work/build_post_peak_upper_no_v11_shadow.py` builds an atomic board from
  the latest ladder generation and the already paper-only peak-timing state.
- `work/account_post_peak_upper_no_v11_forward.py` freezes the first complete
  paper position per settlement station/date, retains all comparison tracks,
  and scores only officially or exchange-confirmed resolved tokens.
- `work/replay_post_peak_upper_no_v11.py` performs causal archive replay:
  timing must be known no later than the book capture, the first ready
  station/date position is frozen, and settlement is joined only for scoring.
- Four resource-bounded systemd units are staged in `deploy/systemd` and were
  installed as the server-68 canary described below.

## No new blind filter

`paper_candidate_status=observation_only` does not delete or block scanning.
It preserves the full ladder and names the missing causal, weather, source, or
execution evidence. Only the one monetary paper lane waits for a complete
passport. This is the same observation/decision separation used for the v10
quarantine.

## Acceptance contract

The v11 hypothesis cannot be called profitable until all of the following are
true on one frozen version:

1. causal replay has no future timing or settlement leakage;
2. the 18 permanent control cases remain fully observable;
3. at least 20 new officially closed paper positions span at least three
   independent market dates;
4. hold PnL is positive after configured entry costs;
5. PnL remains positive without the largest winner;
6. the selected lane beats current YES, current NO, +1 YES, +2 YES, and +1 NO
   on the identical eligible cohort;
7. live, Telegram, risk, and orders remain unchanged.

## Current status

Targeted local tests and compilation pass. The first low-priority causal replay
read the August 1-2 server archives without modifying services:

- 35,426 atomic station generations;
- 572,961 book/weather observations retained;
- the first run exposed one false positive: damaged HKO August 2 with the old
  28.9°C rollover maximum;
- after requiring the repaired HKO source-day epoch, the same replay selected
  zero monetary positions and retained every observation;
- the largest historical readiness gaps were missing cutoff-safe peak timing,
  missing +1 NO books, unavailable station running maxima, and date-misaligned
  legacy source contracts.

This is the correct replay verdict: the old archive cannot prove the new
hypothesis and the known HKO contamination no longer manufactures a profit.
No profitability conclusion is recorded here.

## Local and server acceptance

Commit `b993e6a0` was pushed on `codex/time-to-peak-layer`.

Local acceptance:

- targeted v11 tests: 9 passed;
- related v10, peak-timing, HKO and ladder tests: 97 passed;
- full suite: 4,495 passed, 21 skipped, 178 subtests passed;
- compilation, `git diff --check`, and docs governance passed.

Server 68 received only the new v11 core/builder/accountant/replay files and
four v11 systemd units. Exact SHA-256 hashes match the canonical Mac files.
The initially absent output directories caused a namespace-safe pre-start
failure before any code ran; creating the two empty v11 directories resolved
the installation prerequisite. The units then completed normally.

Three automatic board/accounting observations were completed with:

- 79 atomic-complete city cases per latest board;
- 1,738 observations retained;
- zero ready monetary candidates and zero positions, which is expected at the
  current local phases and evidence state;
- three capture generations, zero version mismatches;
- `new_position_mode=open` for paper positions only;
- live, Telegram, risk, and orders all unchanged/false.

Both v11 timers are enabled and active. The only failed unit remains the
pre-existing unrelated `weather-city-learning-board.service`. The older
peak-timing reader still reaches its 192 MB cap and swap, so a cycle can take
about five minutes; v11 itself completed in seconds after that dependency.

Server 174 was not modified. The v11 files compiled from `/tmp`; health was
warning only for artifact dependencies, Telegram stayed disabled, and go/no-go
remained `wait_supported_rows`.
