# Degree Transition Prospective Shadow

Launch time: `2026-07-23T13:23:14Z`.

## Scope

This is a separate paper/shadow adapter. It does not import Telegram senders,
order executors, live strategy selectors, or risk controls.

Safety flags are fixed in every report and journal event:

- `paper_only=true`
- `shadow_only=true`
- `telegram_sent=false`
- `orders_sent=false`
- `live_flags_changed=false`
- `risk_limits_changed=false`

## Inputs

The adapter reads only bytes appended after launch to:

- `outputs/temperature_ladder_books/books_<UTC date>.jsonl`
- `outputs/us_temperature_ladder_books/books_<UTC date>.jsonl`
- `outputs/pair_market_settlement_cache.json`

The initial cursors were placed at the current EOF. Historical replay rows are
therefore excluded from the prospective sample.

## Contract

- Compare the bucket containing the observed maximum and the next two actual
  ladder levels. This preserves native Fahrenheit ladders such as
  `88/90/92F`; it does not manufacture Celsius-derived steps.
- Preserve `or below` and `or higher` interval bounds.
- Allow at most one active position per ICAO across market dates.
- Require executable ask/depth for entry and executable bid/depth for
  replacement or TP.
- Charge entry, exit, spread, and replacement costs.
- Track full TP25, 25/75, and hold on the same entry.
- Close hold evidence only from the resolved token settlement cache.
- Write separate state, JSONL journal, and aggregate report files.

## Control Replay

Baseline result: `6/6 PASS`.

- Chengdu: confirmed 39C beat speculative 40C.
- Taipei: confirmed YES 34C beat NO 34C.
- Kuala Lumpur: executable YES 34C at 8.7c was admitted.
- Helsinki: a new confirmed maximum replaced the weaker early position.
- Istanbul: a replacement that did not pay for spread and fees was rejected.
- Denver: the native `88/90/92F` ladder was preserved.

Hardening replay adds:

- Moscow: `NO 21C + YES 22C` is one paired city position when simultaneous
  executable asks make the pair economical.
- Buenos Aires: the same pair is rejected when its combined ask is too high.
- A lower live ask is an improvement and triggers re-evaluation; it is not
  rejected as generic `ask_moved`.
- `past_peak` is reopened only when remaining gain and physical evidence still
  support late heating.
- Austin: `103F` remains inside the native `102-103F` interval.
- Preliminary/incomplete settlement data cannot close a paper case.

The control replay is marked `replay_only=true` and
`prospective_sample=false`; it is never included in prospective PnL.

## Runtime

- Host: `68.183.9.4:/opt/weather-hunt/new-chat`
- Timer: `weather-degree-transition-prospective-shadow.timer`
- Interval: 15 minutes with randomized delay.
- Limits: `Nice=19`, `CPUQuota=20%`, `MemoryMax=384M`.
- Initial successful normal cycle used approximately `0.207` CPU seconds.

## Evidence Gate and Report

The machine-readable report is:

`outputs/degree_transition_fee_v4/report.json`

Это канонический отчёт работающего бумажного контура. Каталог
`outputs/degree_transition_hardening_prospective` оставлен только как
исторический снимок раннего запуска и не должен использоваться для текущих
PnL, числа закрытий или проверки свежести службы.

The hardened cohort starts at the current input EOF and is intentionally
separate from `outputs/degree_transition_prospective`. Positions opened by the
pre-hardening adapter remain preserved there, but are not counted toward the
required 20 new independent closed cases.

It contains:

- entries, open positions, and closed cases;
- PnL after costs for all three exit policies;
- PnL without each policy's largest winner;
- unique missed cases and extra-entry invariant violations;
- executable-selection coverage;
- a decision of `keep`, `change_winner_dependent`, or `reject`.

Until there are at least 20 new independent closed cases, the decision is
`insufficient_new_closed_cases`.

State at launch:

- entries: `0`
- closed: `0`
- evidence gate: `0/20`
- decision: `insufficient_new_closed_cases`

No historical attractive examples are counted in this sample.

First completed prospective cycle at `2026-07-23T13:26:16Z`:

- entries/open: `47/47`
- unique active cities: `47`
- units: `36 C`, `11 F`
- open-ended `or below` / `or higher` ranges: `10`
- closed: `0`
- executable-selection coverage: `47/47`
- extra entries: `0`
- evidence gate: `0/20`

These are open observations, not closed evidence and not reported profit.
