# Paper Signal Financial Accounting Plan

## Goal

Observe every concrete weather-market signal without using financial filters
to erase mistakes, while keeping executable evidence and portfolio allocation
as separate causal records.

This work is paper-only and shadow-only. It must not enable live trading,
orders, Telegram, listeners, autobots, or change production risk limits.

## Four Metrics

1. `all_signals_normalized_1usd`
   - every unique causal side+bucket signal;
   - quote-time USD 1 counterfactual;
   - no depth or capital filter;
   - unresolved rows are reported as unscored, never as zero PnL.
2. `executable_normalized_1usd`
   - full contemporaneous ask walk;
   - token, quote timestamp, minimum order, fee schedule;
   - early exit requires a full bid walk;
   - settlement requires final exchange evidence.
3. `allocated_portfolio`
   - versioned chronological allocator;
   - cash, fees, open/close time, one city-date exposure;
   - replacements sell the old position before buying the new one;
   - transition pairs are atomic;
   - this is the only metric that may eventually be called “our PnL”.
4. `missed_prevented`
   - grouped causal counterfactual against the allocated portfolio;
   - overlapping candidates are not additive;
   - missed profit and prevented loss are reported separately.

## Current Implementation Status

Implemented:

- deterministic census and opportunity identifiers;
- protected append-only event envelopes;
- process locking, fsync, partial-tail recovery, idempotent event append;
- mandatory census/execution/allocation event coverage;
- separate all-signal and executable closed-only PnL fields;
- unresolved/unscored coverage and largest-winner sensitivity;
- explicit USD 0 allocation reasons;
- pre-filter Degree Transition census plus row-count/SHA-256 manifest;
- fixed-USD-1 ask-book walk, token/timestamp/minimum-order checks;
- full bid-book exit walk when contemporaneous levels are present;
- official-settlement requirement;
- pure chronological cash/position/replacement lifecycle engine;
- atomic transition-pair lifecycle;
- grouped, order-invariant missed/prevented counterfactual engine;
- server 68 Degree Transition census and restricted accounting runtime;
- two-hour accounting timer with producer-overlap skip, 5% CPU and 384 MiB
  memory limits;
- common producer/accountant lock, so a manifest cannot change during
  reconciliation;
- streaming producer manifest hashing and row counting;
- recoverable UTC-day census rotation into `census_archive`;
- fail-closed accounting when manifest row count or SHA-256 does not verify;
- incremental accountant cursor/state with bounded 10,000-row batches and
  streaming ledger deduplication;
- validated, versioned incremental state with same-cohort rebuild after a
  partial/corrupt state file;
- cumulative largest-winner and missed/prevented diagnostics retained across
  incremental batches;
- hard `financial_claims_ready=false`;
- USD 5 allocation locked.

Not yet implemented:

- source hooks before every Thermal Core and WeatherBuck cap/dedupe;
- per-level fee schedule capture and exact rounding;
- wiring the lifecycle engine into the prospective runtime report;
- wiring grouped counterfactuals into the prospective runtime report;
- official close/outcome ingestion for the new pre-filter cohort;
- 20 independent prospective closes and final financial reconciliation.

## Runtime Plan

Server 68 deployment is active but deliberately infrequent:

1. The producer records an append-only compact census every 15 minutes.
2. The accountant reconciles it no more than once every two hours.
3. The accountant skips a run when the producer is active.
4. The service is private-network, nice/idle I/O, limited to 5% CPU and
   384 MiB memory, and writes only to its dedicated shadow directory.
5. The manifest row count and SHA-256 must verify before a cohort can be
   treated as complete.

Verified on 2026-07-24:

- 35,881 census rows produced;
- 107,643 ledger events: exactly census + execution + allocation;
- 33,225 existing events detected during the incremental bootstrap;
- 34,887 genuinely new events appended;
- a no-change rerun appended zero events and used about 22 MiB peak memory;
- event coverage passed;
- 15,633 mechanically executable observations and 20,248 rejected;
- zero official outcomes, therefore portfolio PnL remains unavailable;
- live, orders, Telegram and risk settings unchanged.

Independent acceptance re-audit on 2026-07-24:

- 74 focused tests passed after adding UTC rollover, bad-manifest and
  incomplete-state recovery cases;
- Mac/server SHA-256 matched for the producer, accountant and ledger code;
- server 68 had zero failed units and verified manifest/state/ledger
  conservation;
- producer ran successfully with `PrivateNetwork=true`,
  `ProtectHome=true`, and `RestrictAddressFamilies=AF_UNIX`;
- server 174 health board returned `status=ok`;
- strict Telegram watcher returned `selected=0 sent=0 failed=0 enabled=False`;
- go/no-go remained `wait_supported_rows`, `closed=0`, `pnl=0`.

## Promotion Gate

No USD 5 paper allocation until all conditions hold:

- at least 20 independent prospective closes;
- positive after-cost allocated PnL;
- positive result without the largest winner;
- full entry and exit depth;
- exact fee evidence;
- no critical weather-source conflict;
- causal portfolio and counterfactual audits pass.
