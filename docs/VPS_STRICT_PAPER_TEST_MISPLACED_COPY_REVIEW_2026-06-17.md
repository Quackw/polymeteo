# VPS Strict Paper Test Misplaced Copy Review 2026-06-17

Status: read-only pairwise diff review. No VPS files were deleted, moved,
renamed, copied, overwritten, staged, or committed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed VPS pair:

```text
test_weather_brain_strict_paper_signal_board.py
tests/test_weather_brain_strict_paper_signal_board.py
```

Fresh hashes:

```text
test_weather_brain_strict_paper_signal_board.py
  d83e323f2c4c0737b8b9ac54c488d83f46353b8ab71d96b97b5fa65c2bec1f46

tests/test_weather_brain_strict_paper_signal_board.py
  a1a0d7e8278bc4b422168ea9e48b2de5d00d9e31e0370c5b214d7bc4873a83dd
```

Fresh comparison:

```text
root misplaced test: 209 lines
canonical server test: 863 lines
similarity: 0.3862
```

## Reference Status

No tracked repo, systemd, or cron reference was found for:

```text
test_weather_brain_strict_paper_signal_board.py
```

## Diff Review

The root misplaced test has no test function that is absent from the canonical
server test.

The canonical server test adds broader scenarios, including:

- soft money-lane strict-review backlog handling;
- trial non-money strategy research-only handling;
- strict-review backlog closed-quality reporting;
- runner-supported gate suppression;
- unknown timing suppression;
- timing-allowed non-candidate reporting;
- source advisory vs core-repair precedence;
- defaulted-price bucket/quote context;
- stale current-decision source diagnostics;
- non-strict decision snapshot mismatch suppression.

Local branch note: the local branch no longer keeps the old monolithic
`tests/test_weather_brain_strict_paper_signal_board.py` file. Its coverage is
split across current focused strict-paper test files.

## Local Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_source_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_candidates.py \
  tests/test_weather_brain_strict_paper_signal_board_repairs.py \
  tests/test_weather_brain_strict_paper_signal_board_context.py \
  tests/test_weather_brain_strict_paper_signal_board_bucket_selection.py \
  tests/test_weather_brain_strict_paper_signal_board_bucket_fallbacks.py \
  tests/test_weather_brain_strict_paper_signal_board_bucket_price.py \
  tests/test_weather_brain_strict_paper_telegram_watcher.py
```

Result:

```text
101 passed in 0.88s
```

## Decision

Classification: stale monolithic misplaced root test copy.

Copy-back decision: do not copy the root misplaced test into the local branch.

Cleanup decision: do not delete from the VPS automatically. It can become a
future cleanup candidate after explicit approval, because no active reference
was found and current local coverage is split and broader.

## Next Safe Step

Continue pairwise review with:

```text
scripts/test_weather_brain_go_no_go_control_board.py
tests/test_weather_brain_go_no_go_control_board.py

scripts/test_weather_brain_paper_trade_simulator.py
tests/test_weather_brain_paper_trade_simulator.py
```
