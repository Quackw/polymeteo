# Polymeteo screenshot repair map — 4 August 2026

This map prevents the latest screenshot findings from being lost. It is
paper/shadow-only and does not authorize live, Telegram, risk, or order changes.

## Formal control cases in this repair series

| Case | File status | Main defect |
|---|---|---|
| Busan 3 Aug | recorded | late wrong NO of an already reached bucket |
| London 3 Aug | recorded | WU 29°C versus false 31°C non-settlement maximum |
| Amsterdam 3 Aug | recorded | WU 31°C versus non-settlement 32°C |
| Milan 3 Aug | recorded | late reheating and source-date mismatch |
| Chongqing 4 Aug | recorded | late 32°C transition, source gap and false green |
| Singapore 4 Aug | recorded | rain/reheat and WU 32°C/33°C conflict |
| New York 3 Aug | recorded in this package | Fahrenheit adjacent-interval replay missing |
| Shenzhen 4 Aug | recorded in this package | 31°C transition and 32°C collapse |
| Guangzhou 4 Aug | recorded in this package | executable confirmed-fact price crash missed during source gap |

## Deduplicated repair contracts

1. Preserve same-station aviation evidence during `source_missing` and expose
   `SOURCE_MISSING_WITH_AVIATION_CONTEXT` without granting monetary permission.
2. Expose `SETTLEMENT_SOURCE_CONFLICT` when same-station running maxima disagree.
3. A nominal `complete` source must not produce a green integrity status while
   source layers disagree.
4. Source receipt times and current YES/current NO/+1 YES/+2 YES books must
   share one capture generation.
5. A cheap ask without causal weather support must remain an observation, not
   select a monetary degree.
6. Degree-transition observation must cover each airport's active peak window,
   not begin after the winner is near 100%.
7. Confirmed-fact market lag, forecast transition, reheating and post-peak fade
   must be graded as separate hypotheses on the same event.

## Implemented in the current local repair

- Source integrity is now a first-class shadow observation.
- Same-station aviation context survives an absent settlement source.
- Conflicting maxima cannot silently produce green health.
- v12 does not expose a monetary selection when timing or source integrity is
  incomplete; alternatives remain recorded.
- Regression cases cover Guangzhou source gap and Singapore-style maximum
  conflict.

## Still requiring causal data

- Minute-level raw WU publication archive for historical crash causes.
- Exact synchronous book depth for every historical screenshot transition.
- Causal replay of New York, Shenzhen, Chongqing, Singapore and Guangzhou.
- New forward examples before any paper-version promotion.
