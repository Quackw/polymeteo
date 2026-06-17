# VPS Telegram Blocker Test Status 2026-06-17

Status: read-only server-only test classification. No local or VPS runtime code
was changed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed server-only file:

```text
root@174.138.0.113:/opt/polymeteo_executor/tests/test_weather_brain_telegram_blocker_board.py
```

Captured server hash:

```text
b608fda7e3178f6c4104013f3c3e49c5c6f6274141b24ddb274584d3256a1056
```

## Server Test Coverage

The VPS-only test is an older monolithic Telegram blocker-board test.

It checks:

- review-only rows explain strategy/core readiness and low probability;
- non-money-lane strategies stay out of Telegram;
- review-only rows with unconfirmed core/market edge get an explicit blocker;
- Telegram-ready rows have no blockers.

## Local Canonical Coverage

Do not copy this server-only file back as-is. The local branch already carries
a newer split Telegram blocker-board suite:

```text
tests/weather_brain_telegram_blocker_board_fixtures.py
tests/test_weather_brain_telegram_blocker_board_states.py
tests/test_weather_brain_telegram_blocker_board_actions.py
tests/test_weather_brain_telegram_blocker_board_market_source.py
```

The local split suite includes the VPS scenarios and broader coverage for gate
audit blockers, late core confidence, fallback probability surfaces, low-core
review bridges, source reliability precedence, hard-source repair precedence,
missing candidate buckets, candidate-bucket market context, fragile weather
context, market-already-moved rows, and source preference review suppression.

## Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_telegram_blocker_board_states.py \
  tests/test_weather_brain_telegram_blocker_board_actions.py \
  tests/test_weather_brain_telegram_blocker_board_market_source.py
```

Result:

```text
27 passed in 0.27s
```

## Decision

Classification: superseded locally by the split Telegram blocker-board test
suite.

Copy-back decision: do not copy back.

Cleanup decision: this VPS-only test can become a future cleanup candidate, but
only after explicit approval and a fresh reference scan on the VPS.

## Server-Only Test Queue

The server-only test queue from
`docs/VPS_SERVER_ONLY_RETENTION_STATUS_2026-06-17.md` is now fully classified.
