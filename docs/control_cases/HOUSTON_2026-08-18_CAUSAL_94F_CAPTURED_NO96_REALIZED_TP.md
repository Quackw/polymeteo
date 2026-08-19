# Houston 2026-08-18 — causal YES94 captured; NO96 realized paper TP

## Verdict

Claim under test: Polymeteo could realistically enter YES 94–95°F around 14¢ before the displayed repricing.

**PROVEN.** At 16:32:13Z, after KHOU reached 90°F, the observer recorded YES94 bid/ask 13/14¢, more than $4,223 ask depth and a complete $1 paper fill. The same 14¢ executable quote remained at 17:18:28Z after KHOU reached 92°F. This proves the causal entry opportunity, not official settlement profit.

## Timeline

- 16:27:03Z: KHOU reports a new local-day maximum of 90°F.
- 16:32:13Z: YES94 is causally captured at bid13¢ / ask14¢; $1 paper fill costs $1.043 after fee.
- 17:17:02Z: KHOU reaches 92°F.
- 17:18:28Z: YES94 remains executable at ask14¢ with more than $2,296 ask depth.
- 17:50:38Z: a separate causal paper position buys NO96 at29¢ for $1.
- 18:16:58Z: KHOU reaches 93°F; YES94 is 26/32¢, but fixed-$1 minimum blocks a new fill.
- 18:56:55Z: KHOU reaches 94°F; YES94 is 18/32¢.
- 19:26:48Z: KHOU reaches 95°F; YES94 remains around19/32¢ in the captured book.
- 21:50:37Z: NO96 closes at depth-proven TP25 with realized paper PnL +$2.196155.
- Screenshot/current page: 94–95°F displays 100%.

## What worked

- Weather edge: the KHOU heating sequence was received with station/date/native-F alignment.
- Timing edge: YES94 was selected and its book captured hours before the final display moved to 100%.
- Execution edge: the 14¢ asks, depth, minimum size, fee and complete paper fill are timestamped.
- Exit layer: the separate NO96 position reached a depth-proven TP and realized +$2.196155 on $1 paper capital.

## What did not work

The correct YES94 entry existed in the station-jump observer but never received a canonical lifecycle owner. Consequently it has no canonical TP25/50/90 history or realized YES94 PnL. This is the same handoff family as the recent Helsinki and Lucknow controls: in the selected three-case cohort, 3/3 had a correct causal receiver outside the canonical owner path. That cohort is diagnostic, not a base-rate profitability estimate.

## Settlement and accounting separation

- Official settlement: pending exact WU KHOU Daily Observations confirmation.
- Realized paper TP: +$2.196155 from NO96 only.
- YES94 observer: causal executable entry, no realized canonical TP.
- YES98 early forecast: open but mark is `NO_EVIDENCE`; it is not counted as profit.

All KHOU18 legs share one station-day economic risk. They are reported separately and are not added together.

## Competing explanations

1. Most supported: genuine station heating caused the market to rotate into 94–95°F; the timestamped KHOU jumps and books support this.
2. Possible but weaker: some late vertical movement reflects thin-book or resolution repricing; the screenshot alone cannot distinguish trades from book withdrawal.
3. Remaining uncertainty: WU fast current is still `history_missing`, so the official winner must not be inferred solely from the 100% display.

## Forward repair test

Do not change thresholds from this case. Test the already identified lifecycle bridge: the first causal, executable current/exact-next receiver must get exactly one canonical paper owner, adaptive minimum sizing and TP25/50/90 tracking. Preserve settlement authority, generation identity and station-day economic deduplication. Live trading, orders, risk and Telegram remain disabled.
