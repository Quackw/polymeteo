# VPS Go/No-Go Test Misplaced Copy Review 2026-06-17

Status: read-only pairwise diff review. No VPS files were deleted, moved,
renamed, copied, overwritten, staged, or committed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed VPS pair:

```text
scripts/test_weather_brain_go_no_go_control_board.py
tests/test_weather_brain_go_no_go_control_board.py
```

Fresh hashes:

```text
scripts/test_weather_brain_go_no_go_control_board.py
  4b92341922faca79c30d97abb690839452f1a5f89482d8a6da8e05a1c0b8268a

tests/test_weather_brain_go_no_go_control_board.py
  f9267e31fe22ed5c7718615204dfd5d9b94a9a11f9fcba2831d4057a3eb0c6c6
```

Fresh comparison:

```text
misplaced scripts/ test: 161 lines
canonical server test: 2726 lines
similarity: 0.1108
```

## Reference Status

No tracked repo, systemd, or cron reference was found for:

```text
scripts/test_weather_brain_go_no_go_control_board.py
```

## Diff Review

The misplaced `scripts/` test has no test function that is absent from the
canonical server test.

The misplaced test covers only the old base checks:

- wait for more supported closes;
- validation window with a positive sample;
- edge-window city concentration failure;
- active quality-repair hold;
- money-lane-only counting.

The canonical server test adds broad coverage for:

- compatibility aliases;
- empty money lane explanations;
- research/strict-review rows outside money counters;
- current money-lane watchlist;
- post-timing and strict effective-flow repair classes;
- source shadow/replay handling;
- source runtime background repair;
- quote-missing and bucket-alignment repair classes;
- model-quality-only filtering;
- quality repair and source drilldown downgrades;
- active P0/P1 lane summaries.

Local branch note: local go/no-go coverage is split across focused files rather
than a single monolithic test.

## Local Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_go_no_go_control_board_basics.py \
  tests/test_weather_brain_go_no_go_control_board_watch_focus.py \
  tests/test_weather_brain_go_no_go_control_board_strict_flow.py \
  tests/test_weather_brain_go_no_go_control_board_post_timing.py \
  tests/test_weather_brain_go_no_go_control_board_quality_repairs.py \
  tests/test_weather_brain_go_no_go_control_board_watchlist.py
```

Result:

```text
85 passed in 0.72s
```

## Decision

Classification: stale misplaced `scripts/` test copy.

Copy-back decision: do not copy the misplaced test into the local branch.

Cleanup decision: do not delete from the VPS automatically. It can become a
future cleanup candidate after explicit approval, because no active reference
was found and current local coverage is split and broader.

## Next Safe Step

Continue pairwise review with:

```text
scripts/test_weather_brain_paper_trade_simulator.py
tests/test_weather_brain_paper_trade_simulator.py
```
