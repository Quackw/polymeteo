# WU exact re-entry shadow retirement — 2026-08-07

## Decision

Freeze the failed `weather-wu-exact-reentry-shadow` paper experiment and
disable only its ten-minute replay timer on server 68. Keep every weather,
order-book, state and scorecard artifact. The experiment is not a canonical
project PnL lane and must not be added to the master ledger.

## Evidence at retirement

- paper cases: `621`;
- closed cases: `561`;
- wins / losses: `10 / 551`;
- realized PnL after recorded costs: `-$509.554216`;
- still-open historical cards: `60`;
- candidates retained: `2704`;
- latest runs opened no new case;
- orders allowed: `false`;
- Telegram allowed: `false`.

Frozen artifact identities on server 68:

- `outputs/wu_exact_reentry_shadow_state.json`:
  `f3439d53e66ffa89348d01e05a807b32caf2c34c8880670476933dbe66cc3d0a`;
- `outputs/wu_exact_reentry_shadow_scorecard.md`:
  `3139211250ec120a7d03e75c9587802cac70a2333d959f28f6fa121436561eda`;
- retired server-only entrypoint `work/build_wu_exact_reentry_shadow.py`:
  `606254d1e136c8aedbe09c4c98da6db8ff7647d48dd135d2e52b0862752daeba`.

## Preservation contract

- Do not delete or rewrite the state, scorecard, candidates or underlying
  `temperature_ladder_books` and WU event journals.
- Record the timer as disabled, not failed.
- The 60 historical open cards remain frozen research observations, not active
  project positions and not official PnL.
- Any revival requires a canonical implementation, a new shadow version,
  causal tests, a no-new-entry closeout mode and a separate operator decision.

No live trading, Telegram delivery, risk setting, order path or weather/book
collector is changed by this retirement.
