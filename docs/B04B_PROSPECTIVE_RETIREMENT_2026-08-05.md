# B04b prospective paper experiment retirement — 2026-08-05

## Decision

Freeze the existing B04b paper scorecard and disable only its daily replay
timer. Do not delete its output or any source ladder journal.

## Evidence

- Scope: `NO` next bucket plus `YES` next-plus-one bucket.
- Prospective rows: 29 proven cases, 16 stations, 11 independent days.
- Pair lane: 13 wins / 16 losses, PnL `-$15.323853`.
- Direct upper-YES lane: 15 wins / 14 losses, PnL `-$6.14104`.
- The job replays already retained `temperature_ladder_books` once per day. It
  does not collect a source and has no Telegram, live, risk or order path.
- Its runtime source is an unversioned server-only dependency graph of four
  Python modules. Keeping it active would preserve a provenance gap without
  adding new observations.

## Preservation contract

- Keep `outputs/b04b_prospective_scorecard.json` and
  `outputs/B04B_PROSPECTIVE_SCORECARD.md`.
- Keep all underlying `outputs/temperature_ladder_books/books_*.jsonl` files.
- Record the timer as disabled, not failed.
- Any future revival requires a canonical versioned implementation, causal
  replay tests and a new shadow version; it must not silently resume this
  frozen experiment.

No model formula, live trading, Telegram, risk or orders are changed by this
retirement.
