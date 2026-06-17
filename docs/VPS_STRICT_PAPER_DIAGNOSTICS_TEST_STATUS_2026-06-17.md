# VPS Strict Paper Diagnostics Test Status 2026-06-17

Status: read-only server-only test classification. No local or VPS runtime code
was changed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed server-only file:

```text
root@174.138.0.113:/opt/polymeteo_executor/tests/test_weather_brain_strict_paper_signal_board_diagnostics.py
```

Captured server hash:

```text
ae9e23564f57fb8b26bd4b0ef05d6c3475718d4c7509319b086f0516b79dd9f7
```

## Server Test Coverage

The VPS-only test is an older monolithic strict-paper diagnostic test.

It checks:

- runner-supported gates do not become strict Telegram candidates;
- defaulted or missing entry prices block operator-watch candidates and are
  reported as gate-relevant price bottlenecks;
- unknown timing blocks otherwise strict-looking rows;
- timing-allowed but non-strict rows are reported as a gate problem without
  weakening Telegram timing policy;
- city timing can mask effective flow without overwriting the raw diagnostic;
- timing-masked rows use city timing as the effective next action;
- passed non-candidate rows fall back to safe Telegram-blocker next actions;
- stale local-date rows are treated as historical, not active repair;
- preheat wait is a waiting condition, not a repair class;
- timing-allowed soft rows expose closeout/core-low/source-advisory reasons.

## Local Canonical Coverage

Do not copy this server-only file back as-is. The local branch already carries
a newer split strict-paper diagnostic suite:

```text
tests/weather_brain_strict_paper_signal_board_fixtures.py
tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py
tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py
tests/test_weather_brain_strict_paper_signal_board_repairs.py
tests/test_weather_brain_strict_paper_signal_board_candidates.py
tests/test_weather_brain_strict_paper_signal_board_bucket_selection.py
tests/test_weather_brain_strict_paper_signal_board_bucket_fallbacks.py
tests/test_weather_brain_strict_paper_signal_board_bucket_price.py
tests/test_weather_brain_strict_paper_signal_board_source_diagnostics.py
tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py
tests/test_weather_brain_strict_paper_signal_board_context.py
tests/test_weather_brain_strict_paper_telegram_watcher.py
```

The local split suite includes the VPS scenarios and broader coverage for
strict candidates, price context, bucket selection, source diagnostics, repair
worklists, strict-review backlog, Telegram watcher safety, and model-quality
context suppression.

## Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_repairs.py \
  tests/test_weather_brain_strict_paper_signal_board_candidates.py \
  tests/test_weather_brain_strict_paper_signal_board_bucket_selection.py \
  tests/test_weather_brain_strict_paper_signal_board_bucket_fallbacks.py \
  tests/test_weather_brain_strict_paper_signal_board_bucket_price.py \
  tests/test_weather_brain_strict_paper_signal_board_source_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_context.py \
  tests/test_weather_brain_strict_paper_telegram_watcher.py
```

Result:

```text
94 passed in 0.87s
```

## Decision

Classification: superseded locally by the split strict-paper diagnostic test
suite.

Copy-back decision: do not copy back.

Cleanup decision: this VPS-only test can become a future cleanup candidate, but
only after explicit approval and a fresh reference scan on the VPS.

## Remaining Server-Only Test

Still requires one-by-one classification:

```text
tests/test_weather_brain_telegram_blocker_board.py
```
