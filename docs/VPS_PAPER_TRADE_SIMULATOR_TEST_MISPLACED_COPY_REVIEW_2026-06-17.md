# VPS Paper Trade Simulator Test Misplaced Copy Review 2026-06-17

Status: read-only pairwise diff review plus local diagnostic-label repair. No
VPS files were deleted, moved, renamed, copied, overwritten, staged, or
committed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed VPS pair:

```text
scripts/test_weather_brain_paper_trade_simulator.py
tests/test_weather_brain_paper_trade_simulator.py
```

Fresh hashes:

```text
scripts/test_weather_brain_paper_trade_simulator.py
  76d919f1ce6a7416f001a9867e5a661e281c4e9eafb057ad6fc0be6829b2be4d

tests/test_weather_brain_paper_trade_simulator.py
  70d94134f905fdeb47c4a796083169f76d66aed1d2bd896cabce18a0473a9c57
```

Fresh comparison:

```text
misplaced scripts/ test: 469 lines
canonical server test: 1050 lines
similarity: 0.6122
```

## Reference Status

No tracked repo, systemd, or cron reference was found for:

```text
scripts/test_weather_brain_paper_trade_simulator.py
```

## Diff Review

The misplaced `scripts/` test has no test function that is absent from the
canonical server test.

The canonical server test adds broader scenarios, including:

- duplicate alignment case handling;
- duplicate paper-case conservative blocker preservation;
- trial lane handling for printed-bucket, confirmed-bucket, fast-warm, and
  yes-ladder strategies;
- soft paper lane rules for primary uncertainty, active P1 gaps, source blocks,
  early NO pricing, missing strategy prices, and candidate bucket market
  context;
- local-date truth lookup protection;
- preflip context timing and bucket price protection.

Local branch note: local paper simulator coverage is split across focused files
rather than a single monolithic test.

## Local Diagnostic Repair

The focused local paper simulator suite surfaced a diagnostic-label mismatch:

```text
post_window_repair_class = strategy_above_candidate_quote_missing_after_window
post_timing_primary_blocker_class = strategy_above_candidate_quote_missing_current
```

The code already normalized the final `post_window_repair_class`, but left the
row-level post-timing blocker in current-form. The local fix keeps the behavior
read-only and normalizes `post_timing_primary_blocker_class` to the same
post-window class when the row is already a post-window repair candidate.

This changes diagnostic wording only. It does not change paper permission,
Telegram gating, live flags, risk, or orders.

## Local Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_paper_trade_simulator_outcomes.py \
  tests/test_weather_brain_paper_trade_simulator_lanes.py \
  tests/test_weather_brain_paper_trade_simulator_lineage.py \
  tests/test_weather_brain_paper_trade_simulator_dedup.py \
  tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_runtime_focus_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_current_repair_focus.py \
  tests/test_weather_brain_paper_trade_simulator_repair_focus.py
```

Result:

```text
114 passed in 0.79s
```

Required smoke verification after the local diagnostic-label repair:

```bash
bash scripts/runner_safety_smoke.sh
bash scripts/money_weather_brain_smoke.sh
/Users/mac/miniforge3/bin/python3 scripts/docs_inventory.py --no-write --fail-on-governance-gap
```

Results:

```text
runner_safety_smoke: 39 passed
money_weather_brain_smoke: 232 passed
docs_inventory governance_missing=[]
```

## Decision

Classification: stale misplaced `scripts/` test copy.

Copy-back decision: do not copy the misplaced test into the local branch.

Cleanup decision: do not delete from the VPS automatically. It can become a
future cleanup candidate after explicit approval, because no active reference
was found and current local coverage is split and broader.

## Misplaced Pair Queue

All five misplaced divergent pairs from
`docs/VPS_MISPLACED_COPY_REFERENCE_SCAN_2026-06-17.md` have now been reviewed.
