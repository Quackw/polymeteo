# WeatherBuck marginal-value review and entry freeze — 2026-08-17

## Decision

WeatherBuck remains a paper-only historical and closeout observer, but it no
longer opens or replaces positions. The server runner is activated with
`--closeout-only`. Existing positions continue to receive quote/TP-lane updates
and official settlement. No history was deleted.

This is an operational freeze, not a claim that WeatherBuck can never contain
a useful signal. A useful mechanic may be extracted later only into a new,
forward-only cohort after causal and executable evidence exists.

## Evidence boundary and marginal comparison

- Comparison boundary: Cycle 6 confirmed-transition activation at
  `2026-08-15T20:57:47.184232+00:00`.
- WeatherBuck positions opened after the boundary: `60` across `60`
  station-days.
- Entry capital represented by those positions: `$63.00`.
- Exact entry quote timestamps: `60/60`.
- Officially closed after-boundary WeatherBuck positions at review time: `0`.
- Simulated TP25 closures: `15`, displayed PnL `$9.257606`; largest case
  `$2.021667`, so `$7.235939` without it.
- Simulated quick closures: `19`, displayed PnL `$5.051293`; largest case
  `$2.021667`, so `$3.029626` without it.
- Exact station/date/token overlap with Cycle 6 opportunities: `0`.
- Station/date overlap with a different token: `2` (`ZGSZ 2026-08-16` and
  `LLBG 2026-08-17`). These are overlapping economic weather risks and must
  not be added to Cycle 6 PnL.

The TP figures are censored comparison lanes: they contain positions that
reached a target while all 60 official outcomes were still unresolved. They
are not official settlement PnL and do not prove an independent profitable
strategy. WeatherBuck therefore had no proven marginal contribution at the
review boundary, while continuing to grow the state and operational load.

## Runtime contract

- New observations are still recorded.
- Otherwise eligible new entries receive
  `closeout_only_new_entry_frozen`.
- No new positions or replacements are allowed.
- Existing positions continue through TP observations and official settlement.
- `paper_only=true`; Telegram, live, risk, and order permissions remain false.
- The upstream board remains available only because existing positions need
  fresh quotes and settlement evidence. It can be retired after the open book
  is fully closed and archived.

## Canary

The first server68 closeout-only canary completed successfully on
`2026-08-17`:

- positions before/after: `1146 -> 1146`;
- open positions before/after: `884 -> 884`;
- fresh observations in the run: `141`;
- otherwise eligible entries explicitly frozen: `65`;
- service result: success; timer remained active;
- server backup:
  `/opt/weather-hunt/new-chat/backups/20260817T0727Z_weatherbuck_closeout_only`.

WeatherBuck results remain separate from Cycle 6 official settlement,
realized paper TP, and open mark-to-market.
