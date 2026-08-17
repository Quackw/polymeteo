# Paper execution engine v1 — architecture closure

Date: 2026-08-17

## Outcome

The repeated paper-execution arithmetic used by the current weather strategies
is now implemented once in `core/paper_execution_engine_v1.py`.  The migration
does not alter candidate selection, activation boundaries, stake policy,
market-versus-limit gates, or TP activation policy.  It does not enable live
trading, orders, risk changes, or Telegram.

The shared layer owns only:

- normalized order-book levels;
- cash-constrained ask VWAP with full-depth/all-or-none execution;
- share-constrained bid VWAP with full-depth/all-or-none execution;
- Polymarket fee arithmetic;
- bid-side mark, net proceeds, PnL, and return;
- deterministic consumption of split bid depth.

## Deliberately separate strategy policy

| Strategy | Paper stake | Entry execution evidence | TP activation |
| --- | ---: | --- | --- |
| `weather_confirmed_transition_cycle6_v1` | $1 | precomputed causal `$1` fill | only after settlement-authorized target reached |
| `weather_confirmed_rotation_cycle6_v1` | $10 | visible causal ask-depth VWAP | only after settlement-authorized target reached |
| `pre_rotation_market_lag_receiver_v1` | $10 | visible causal ask-depth VWAP | movement observation; no target-reached gate |

These differences are policy, not duplicated arithmetic.  Unifying them would
change the frozen strategies and was therefore explicitly excluded.

## Fresh proof

- Independent legacy-formula vectors and boundary tests: passing.
- Related execution/runtime/systemd tests: 73 passed.
- Full local suite: **5921 passed, 29 skipped, 180 subtests passed, 0 failed**.
- Server68 compatibility audit over current atomic books: **1254 comparisons,
  0 mismatches**.
- Cloned-state closeout-only canary: no opportunity/entry-economic mutation;
  the lag receiver changed only its open-mark timestamp/mark observation.
- Server68 runtime identity: **261/261 PROVEN**.
- Server68 systemd unit verification: passed; failed units: **0**.
- Runtime topology: 85 PROVEN and one pre-existing unrelated NO_EVIDENCE unit,
  `polymeteo-cloudflare-status-68.service`, because its external helper is not
  registered in the canonical weather runtime manifest.
- Server resources after canary: disk 69% used (about 25 GB free), about 2.8 GB
  memory available, about 75 MB swap used, no recent runtime failure introduced.

## Dale Proof capsule

| Atomic claim | Verdict | Direct evidence |
| --- | --- | --- |
| Shared arithmetic is backward-compatible | PROVEN | independent reference tests and 1254/1254 real-book comparisons |
| The three strategy policies were not collapsed into one | PROVEN | explicit audit policy matrix and unchanged strategy contracts |
| Existing entry economics survived the server canary | PROVEN | cloned live states; no opportunity/entry-economic difference |
| Deployed code equals the frozen manifest | PROVEN | server68 runtime identity 261/261 |
| The repair is paper/shadow-only | PROVEN | safety contract: no live, orders, risk, Telegram, or decision influence |
| The repair itself improves profitability | UNPROVEN | it removes execution-accounting divergence but creates no new signal or entry |

## Meaning for entries, exits, and profit

Future paper results from these strategies now use the same tested VWAP, fee,
depth, and bid-exit arithmetic.  This prevents a strategy from appearing better
or worse merely because it calculated execution differently.  It does not add
entries and does not make Cycle 6 profitable by itself; the profit question
still requires independent forward entries, realized paper TP, and official
settlement, reported separately and deduplicated by economic risk.
