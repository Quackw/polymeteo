# Paper trades: fresh server68 snapshot, 2026-09-08 10:21 UTC

User asked whether there are already trade results. Read-only review; no model, service, risk, order or Telegram changes.

## Identity and freshness

Local supported orientation flag is `--target server68` (the skill example `--surface` is absent from this local CLI). Orientation succeeded10:17:25UTC; server PnL envelope10:17:43UTC is PROVEN, paper_strategy_state, correct server68 root. New experiment identities and epochs additionally checked against their own report/SQLite metadata and frozen runtime code audit. Old Cycle reports in the envelope are not used as results of the new model.

Runtime code audit PROVEN. Relevant hourly source, outcome scorer, independent paper accounting and stream-paper units last completed successfully. The host also has13 failed units including old probes and unrelated runtime services; no claim that the entire server is healthy. No executor PnL from174 was used.

## New stream-confirmed paper experiment

Identity04966cdecaec8d0106a0153298e1f928fc81469ea01bc299e55da3b4f44f6b38; epoch07:57:50.524159UTC. Report10:18:17.729692UTC; read-only SQLite snapshot10:20:57UTC agrees with its position totals.

- 888 decisions across12 alternative portfolios, covering47 unique station/date markets, all September8.
- 497 attempt records;715 simulated filled legs;485 open scenarios including12 partial baskets. These are overlapping alternatives, not additive independent trades or real exchange fills.
- Every one of the47 events has at least one positive simulated fill. No closed rows, zero realized/closed paper PnL in every portfolio, no quarantined forecasts/events.
- Per-portfolio reserved cash ranges$4.86057–$15.00613; these amounts are not summed into an actual account balance. The decayed-bias Exact portfolio has46 opens / $6.38371 reserved, its basket alternative47 opens / $12.71139 reserved.
-391 NO_ENTRY records:267 already-open protections;98 unavailable probabilities;14 no net edge;3 minimum-size/budget plus no edge;9 stale/future decision quotes.12 UNFILLED records. Thus zero new fills in the latest pass does not imply no existing positions.

## Earlier paper experiment: first nonzero closed results

Identity269bcbda3273c9671a68e1b297b7420c8af282dc19e00bbd599f6fa39eec0fd1; epoch03:17:12.949210UTC. Latest report10:17:51.153257UTC.15 closed scenarios across three September7 events; all losing. Each filled position cost$0.005 plus$0.00025 in the cash-fee scenario, zero payout, PnL−$0.00525. Share-fee scenario−$0.005. These are simulations without exchange execution receipts.

| Event | Losing filled range | Alternative closed scenarios |
|---|---|---:|
| Dallas, Sep7 | 96–97°F | 4 baskets |
| Houston, Sep7 | 96–97°F | 5 Exact +5 baskets |
| San Francisco, Sep7 | 84–85°F | 1 basket |

Closed cash-fee PnL per portfolio: −$0.00525 for each of five Exact alternatives with a close; −$0.01050 for each of five basket alternatives with two closes; saved_native_full alternatives have no closes and$0. Do not sum alternative portfolios. No winners, so removing the largest winner does not change these closed figures. No open-position mark or TP result is claimed.

Outcome evidence was received06:43UTC for Dallas/Houston and08:38UTC for San Francisco; this review discovered those existing records, it did not generate new closes. Forecast failure mechanism has not yet been reconstructed: losing cheap tail contracts are an observed outcome, not proof that every model/source is bad.

## Next concrete work

Replay the three losing historical decisions against information available at decision time, especially end-of-day remaining-temperature probability and the one filled leg of partial baskets. Preserve frozen experiment weights; compare upcoming September8 official outcomes across the12 portfolios. Profit remains unproven and no live change is authorized. Evidence: source_identity.json, snapshot.json, details.json in outputs/trade_status_2026-09-08_1017/.
