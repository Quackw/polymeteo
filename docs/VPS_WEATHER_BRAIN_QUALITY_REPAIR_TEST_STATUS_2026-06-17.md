# VPS Weather-Brain Quality Repair Test Status 2026-06-17

Status: read-only server-only test classification. No local or VPS runtime code
was changed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed server-only file:

```text
root@174.138.0.113:/opt/polymeteo_executor/tests/test_weather_brain_quality_repair_action_board.py
```

Captured server hash:

```text
b29047d33d6ba1ef72cd9528b85bea7ec0ec863fc191a4f8a5699e09eaf49b2b
```

## Server Test Coverage

The VPS-only test is an older monolithic test for
`scripts/weather_brain_quality_repair_action_board.py`.

It checks:

- the quality repair board remains read-only;
- core forecast and trading logic are not changed;
- Telegram messages and orders are not sent;
- live/risk flags remain disabled;
- source reliability, forecast calibration, probability calibration,
  calibration hardening, source drilldown, probability overconfidence, and
  consensus actions are prioritized;
- a zero-scored probability calibration action is suppressed when observations
  are already scored.

## Local Canonical Coverage

Do not copy this server-only file back as-is. The local branch already carries
a newer split test suite for the same behavior:

```text
tests/weather_brain_quality_repair_action_board_fixtures.py
tests/test_weather_brain_quality_repair_action_board_probability.py
tests/test_weather_brain_quality_repair_action_board_probability_context.py
tests/test_weather_brain_quality_repair_action_board_source.py
tests/test_weather_brain_quality_repair_action_board_source_focus.py
tests/test_weather_brain_quality_repair_action_board_source_timing.py
tests/test_weather_brain_parallel_hardening_board.py
tests/test_weather_brain_p2_money_repair_worklist.py
```

The local fixture is broader than the VPS fixture. It covers probability
repair, Telegram blocker inputs, strict signal inputs, paper simulator inputs,
soft-support context, core-error context, bucket-probability context, tooling
readiness, source quality execution, go/no-go context, hardening rows,
calibration rows, gap rows, settlement rows, and consensus rows.

## Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_quality_repair_action_board_probability.py \
  tests/test_weather_brain_quality_repair_action_board_probability_context.py \
  tests/test_weather_brain_quality_repair_action_board_source.py \
  tests/test_weather_brain_quality_repair_action_board_source_focus.py \
  tests/test_weather_brain_quality_repair_action_board_source_timing.py \
  tests/test_weather_brain_parallel_hardening_board.py \
  tests/test_weather_brain_p2_money_repair_worklist.py
```

Result:

```text
88 passed in 0.93s
```

## Decision

Classification: superseded locally by the split quality-repair action-board
test suite.

Copy-back decision: do not copy back.

Cleanup decision: this VPS-only test can become a future cleanup candidate, but
only after explicit approval and a fresh reference scan on the VPS.

## Remaining Server-Only Tests

Still require one-by-one classification:

```text
tests/test_weather_brain_strict_paper_signal_board_diagnostics.py
tests/test_weather_brain_telegram_blocker_board.py
```
