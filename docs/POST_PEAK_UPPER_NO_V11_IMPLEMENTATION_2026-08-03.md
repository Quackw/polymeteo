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
- Four resource-bounded systemd units are staged in `deploy/systemd`. They
  are not installed merely by existing in Git.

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
