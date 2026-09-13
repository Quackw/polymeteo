# POST_PEAK_UPPER_NO timing / price v1

## Purpose

`post_peak_upper_no_timing_price_v1` is an observer-only evidence layer for
the active `POST_PEAK_UPPER_NO` observer embedded in Airport Degree Transition
Shadow v1. It answers one narrow question:

> Was the `+1 NO` executable before safe post-peak cooling confirmation, and
> what happened to its price and book by the time that confirmation arrived?

It does not replace or restart standalone v11. It does not create positions,
calculate strategy PnL, authorize paper money, promote a model, send Telegram,
place orders, or alter live/risk settings.

## Input and causal identity

The analyzer tails complete records from:

`outputs/airport_degree_transition_shadow_v1/journal/airport_degree_transition_YYYY-MM-DD.jsonl`

Each source row already binds the weather/timing decision and all market roles
to one `capture_generation_id`. Cases are keyed by:

`settlement station | local market date | +1 NO token`

Using the token in the identity prevents a current-bucket rotation from
silently merging two different contracts.

The optional settlement join reads only proven resolved-token payouts from
`outputs/pair_market_settlement_cache.json`. Payout is reported as an outcome,
not converted into a hypothetical position or PnL.

## Evidence retained

For every target the compact state retains:

- first observation;
- last observation before confirmation;
- lowest executable `$1` ask before confirmation;
- lowest pre-confirmation quote with enough real bid depth to reverse the fill;
- first causal `AFTER_EXPECTED_WINDOW + COOLING_STARTED` confirmation;
- first available observations at approximately `0/5/10/20/30` minutes after
  confirmation, including their actual offset;
- running station-day maximum after confirmation and any observed late cross;
- official final temperature when present in the causal journal;
- resolved NO-token payout when present in the canonical settlement cache.

Missing asks, bids, source rows, milestone windows and settlements remain
missing. They are never inferred.

## Price classifications

- `not_confirmed`
- `no_executable_pre_confirmation_quote`
- `ask_disappeared_or_not_executable_at_confirmation`
- `repriced_up_before_safe_confirmation`
- `repriced_down_at_confirmation`
- `price_unchanged_at_confirmation`

No price threshold is fitted in v1. The report measures the observed price
change instead of declaring an arbitrary definition of “cheap”.

## Incremental behavior

The state stores byte offsets and processed generation IDs. A normal refresh
reads only newly completed JSONL lines. A partial final line is left unread
until the writer completes it. Truncation or inode replacement restarts that
file from byte zero, while generation deduplication prevents double counting.

The production unit uses `--start-at-end-if-new`: its first run records the
current journal EOF, seeds one current generation from the active airport
`latest.json`, and then reads only newly appended complete lines. By default
only the newest daily journal file is tailed. This keeps installation bounded
and allows new cases to accumulate causally from that point. Historical files
can be supplied explicitly for a separate offline replay; they are not
automatically backfilled into forward evidence.

## Outputs

- `outputs/post_peak_upper_no_timing_price_v1/state.json`
- `outputs/post_peak_upper_no_timing_price_v1/latest.json`
- `outputs/post_peak_upper_no_timing_price_v1/latest.md`

The only writable runtime path in the supplied systemd sandbox is this output
directory.

## Manual run

```bash
python3 -B scripts/post_peak_upper_no_timing_price_v1.py
```

For an isolated fixture or historical day:

```bash
python3 -B scripts/post_peak_upper_no_timing_price_v1.py \
  --journal /path/to/airport_degree_transition_2026-08-26.jsonl \
  --state /tmp/post_peak_timing_price/state.json \
  --output-json /tmp/post_peak_timing_price/latest.json \
  --output-md /tmp/post_peak_timing_price/latest.md
```

## Runtime unit

- `weather-post-peak-upper-no-timing-price-v1.service`
- `weather-post-peak-upper-no-timing-price-v1.timer`

The timer refreshes every ten minutes. The service is low-priority,
network-isolated, CPU/memory bounded, and ordered after the active airport
observer. It does not enable or call the frozen standalone v11 shadow or
forward accountant.

## Interpretation boundary

This layer can prove that a plausible quote existed before safe confirmation
and disappeared or repriced before the strategy became observable. That is a
timing/execution result, not proof that the earlier quote was a safe trade.
Promotion requires a separately frozen late-cross probability model, negative
cases, multiple independent dates and official outcomes.
