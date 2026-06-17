# VPS Strict Paper Misplaced Copy Review 2026-06-17

Status: read-only pairwise diff review. No VPS files were deleted, moved,
renamed, copied, overwritten, staged, or committed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed VPS pair:

```text
weather_brain_strict_paper_signal_board.py
scripts/weather_brain_strict_paper_signal_board.py
```

Fresh hashes:

```text
weather_brain_strict_paper_signal_board.py
  ba0812116812eedcf87a6a6bce81c77d860a452935c9fce6ca4b7c588db0a79f

scripts/weather_brain_strict_paper_signal_board.py
  ed2270b34678a29a9ef0ab4f121bfb64395b24400c704e6e72f1e9351e149dd5
```

Fresh comparison:

```text
root misplaced copy: 479 lines
canonical script: 915 lines
similarity: 0.1994
```

## Reference Status

The active VPS runner references the canonical path:

```text
scripts/thermal_core_live_micro_runner.sh
  run_py scripts/weather_brain_strict_paper_signal_board.py
```

No tracked repo, systemd, or cron reference was found for:

```text
weather_brain_strict_paper_signal_board.py
```

## Diff Review

The root misplaced copy is an older monolithic strict-paper board. It still
defines local versions of helpers such as:

```text
candidate_row
signal_blockers
price_diagnostic_class
price_required_for_strict_watch
source_diagnostic_class
render_markdown
```

The canonical script imports the current split helper surface instead:

```text
scripts/weather_brain_strict_signal_context.py
scripts/weather_brain_strict_signal_io.py
scripts/weather_brain_strict_review_backlog.py
scripts/weather_brain_strict_price_context.py
scripts/weather_brain_strict_price_operator_detail.py
scripts/weather_brain_strict_repair_classes.py
scripts/weather_brain_strict_signal_outputs.py
scripts/weather_brain_strict_flow_repair_worklist.py
scripts/weather_brain_strict_signal_candidate_helpers.py
scripts/weather_brain_strict_timing_diagnostics.py
scripts/weather_brain_strict_signal_payload.py
```

The canonical script also reads more current diagnostic inputs:

```text
weather_brain_pre_flip_alert_board.json
weather_brain_decision_board.json
weather_brain_city_entry_timing_board.json
weather_brain_telegram_blocker_board.json
weather_brain_source_reliability_drilldown_board.json
```

It removes `weather_brain_runner_supported` from `ALLOWED_GATES`, tracks closed
outcomes, current strict-ready brain verdicts, timing-allowed non-candidate
details, timing-masked repair summaries, price relevance summaries, source
repair classes, strict-review backlog diagnostics, and current money-lane watch
focus.

Interpretation: the canonical `scripts/` file is the newer active board. The
root misplaced copy preserves an older monolithic implementation and lacks the
current helper split and diagnostic inputs.

## Local Verification

An attempted old monolithic test path no longer exists locally:

```text
tests/test_weather_brain_strict_paper_signal_board.py
```

That is expected because local coverage is now split. Focused local
verification:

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
101 passed in 0.80s
```

## Decision

Classification: stale monolithic misplaced root copy.

Copy-back decision: do not copy the root misplaced file into the local branch.

Cleanup decision: do not delete from the VPS automatically. It can become a
future cleanup candidate after explicit approval, because the active runner uses
the canonical `scripts/` path and the misplaced copy lacks current strict-paper
diagnostic hardening.

## Next Safe Step

Continue pairwise review with misplaced test copies:

```text
test_weather_brain_strict_paper_signal_board.py
tests/test_weather_brain_strict_paper_signal_board.py

scripts/test_weather_brain_go_no_go_control_board.py
tests/test_weather_brain_go_no_go_control_board.py

scripts/test_weather_brain_paper_trade_simulator.py
tests/test_weather_brain_paper_trade_simulator.py
```
