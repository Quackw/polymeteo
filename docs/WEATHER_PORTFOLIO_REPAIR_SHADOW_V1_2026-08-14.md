# Weather portfolio repair shadow v1

## Purpose

This forward-only observer adds three visible research ledgers without changing
the active weather-reprice laboratory, formulas, positions, exits, or risk:

1. `CHEAP_LOTTERY_ISOLATION` — every HOLD entry at an average executable ask
   of 5 cents or less. Cheap convex tickets are measured separately instead of
   being allowed to hide the quality of the core selector.
2. `LATE_HIGH_WATER_INVALIDATION` — entries into a bucket above the
   settlement-authorized running maximum, paired with the laboratory's existing
   causal invalidation and executable-exit receipts. This is a counterfactual
   observer; it does not close or rewrite a position.
3. `CORE_CONVEX_PORTFOLIO_SPLIT` — mutually exclusive `CORE_REACHED`,
   `CONVEX_CHEAP`, and `RESEARCH_OTHER` ledgers. Only one `HOLD_OFFICIAL` row is
   counted for each entry group, so the five exit-policy mirrors cannot inflate
   the result.

## Honest money contract

Each line always shows entries, capital, official closes, pending settlements,
official PnL, the largest winner, PnL without the largest winner, and fresh open
mark where available. `profit_proven` stays false: promotion remains a separate
decision after enough independent official closes.

The canonical human report is:

`outputs/weather_portfolio_repair_shadow_v1/latest.md`

The machine report is:

`outputs/weather_portfolio_repair_shadow_v1/latest.json`

Both daily reviews and cycle reviews must display all three top-level lines,
including zero-entry rows. This prevents a quiet or losing line from vanishing
from the operator's memory.

## Activation and safety

Initialization creates a sealed state with a new activation boundary. Entries
at or before the boundary are excluded; existing cycles are not rewritten.
The observer is paper/shadow only, has no network, credentials, Telegram,
order, live, monetary, or risk authority, and may write only its own output
directory.
