# Singapore WSSS, 2026-09-09: NEXT_REACHED versus final exact bucket

Read-only production reconstruction, 2026-09-09. Scope: Transition V2 natural paper position dac99ce3825c093ee9ba8b83a66469fa5748f81fa3914a7c6a354c8741430e53, not all strategy owners. Runtime root@68.183.9.4:/opt/weather-hunt/new-chat. No trading, risk or production changes.

## Evidence and ownership

Local snapshots: outputs/singapore_loss_20260909/runtime_evidence.json, supplement.json, value_code.txt. They preserve the position, 345 lifecycle evaluations, entry card, immutable pinned source bundle and relevant production source code. Source bundle digest 93ed6289c6f198bd64991b29b070de04ba442dfccd6270a876c63bd5d4fe2789 identifies the pinned archive; digest not independently recomputed in this review.

SOURCE AviationWeather batch / NOAA WSSS → source receipt / station_max_jump_atomic_v1 → pinned atomic bundle → transition_v2_shadow_observer_v1 p_next → transition_v2_canary1_observer_v1 card → transition_v2_natural_paper_bridge_v1 position → lifecycle / exact-token settlement cache. The upstream shadow label does not imply its probability is economically unused: the downstream bridge consumes the card. Parallel probability_surface is preserved context, not the probability used by the entry value formula. Other paper owners were not exhaustively reconciled; conclusions apply to this position.

## Reconstructed facts

All times below Singapore UTC+8 unless explicitly UTC.

- 09:00: WSSS observed 30°C, advancing recorded reached maximum 29→30.
- 09:00:47: aviation context first-seen timestamp; 09:01:36: authoritative request receipt timestamp. These are separate stages for the same observation ID, not interchangeable latency measurements.
- 09:03:57: request emitted; 09:04:04.815: entry book; 09:04:05: decision snapshot. Observation-to-decision ~245 seconds, request receipt-to-book ~149 seconds. This example does not demonstrate a 30-minute delivery delay or a lead over market participants.
- YES exact 31°C bought in paper at 4 cents: 25 shares, $1 gross plus $0.048 simulated fee, $1.048 total. Bid was 2 cents; YES32 ask was 52 cents.
- Main probability calibrated_p_next=0.9758891117454489. Card net value=0.9339691117454488 per share. Parallel final-maximum distribution assigned 31°C=0.36650927 and 32°C=0.46227962, mean Tmax=31.646°C. This alternate forecast is not established ground truth or a validated replacement.
- 09:14:31: best recorded executable full-position exit, net proceeds $0.4755, loss $0.5725. There were 91 executable marks; none profitable. This cannot rule out unrecorded transient quotes between checks.
- 242 evaluations found insufficient full-position bid depth; 11 later book fetch failures occurred 00:19–00:41 next day. Partial exits were not evaluated as a replacement policy here.
- Weather closeout records 33°C, first maximum 14:00 (06:00 UTC). Exact YES31 token received payout 0 in the settlement cache: market closed 00:32:01 next day, fetched 00:42:39, lifecycle processed 00:44:11. Realized paper loss $1.048. Independent fresh Gamma HTTP probe returned 403, so the review does not independently certify the winning token; 33°C is supported by the weather closeout, zero payout by the runtime exact-token settlement receipt.

## Finding: PROVEN semantic mismatch; causal loss avoidance UNPROVEN

Production core/transition_outcome_labels_v2.py labels next_reached as final_max_c >= next bucket lower bound. It does not require final maximum below that bucket upper bound. core/transition_canary_readiness_v2.py lines 306–315 uses calibrated_p_next minus executable VWAP minus fee per share as exact-token value. A probability of reaching the next threshold is therefore priced like a probability of winning the exact final bucket.

For this archived interval, P(Tmax >=30.5) differs from P(30.5<=Tmax<31.5). A final maximum of 33 satisfies the NEXT_REACHED label while YES31 loses. Separate reporting/rounding contract must still govern interval interpretation.

Exit policy FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1 takes the first recorded executable +25% net return, otherwise holds to official resolution. No weather-invalidated exit is established by this policy. There is no evidence this position reached the take-profit condition.

Two contributing explanations are supported: (1) objective/contract mismatch inflates reported advantage; (2) adverse bid/ask spread, shallow bid depth and hold-to-resolution policy expose a cheap exact bucket to full loss. Missing profitable exit and API delay are not proven primary causes. Correcting probability alone would not demonstrably prevent this entry: even the alternate 36.7% exceeds its 4-cent ask. No replacement PnL claim is justified.

## Learning and next validation

Mechanism: next_reached_probability_used_as_exact_final_bucket_value. Earlier Houston/Dallas September 7 loss reviews discuss achieved temperature versus final stop; related conceptual warning, not proof of identical code failure or recurrence frequency. This review establishes one position with the code/data mismatch.

Repair candidate: explicitly type probability targets; only a calibrated final-bucket distribution may value settlement YES. A separate reaching-threshold strategy requires its own prospective exit/price-response model, not a settlement payoff formula. Validate on all frozen decisions, including skipped and losing examples, fees, depth and future observations. Do not tune on this winner alone. Faster APIs do not resolve the demonstrated probability mismatch.

## Follow-up: 33°C was observed intraday, not only at closeout

Additional read-only capture: outputs/singapore_loss_20260909/intraday_temperature_cards.json. Four WSSS reached cards establish 30→31→32→33 during September 9. At 33°C: observation 06:00:00 UTC (14:00 Singapore), source receipt 06:00:57, decision snapshot 06:01:18.406793, persisted Canary card 06:01:32.685428. Thus collection lag was 57 seconds; observation-to-decision 78.407 seconds; persisted card after 92.685 seconds. Card d8aeb8ee344e3feb6946656152b67495a72cae8ad2527727af51e621ddd10cdd. This proves downstream transition processing of 33°C before market close, not a trade execution. Existing YES31 position nevertheless remained under TP25-or-official lifecycle policy. Receipt of a higher reached maximum was not an automatic weather-invalidated exit under that policy.

## Follow-up: market transition YES32 → YES33

Evidence: market_32_33_timeline.json (164 selected YES32/YES33 quote rows from production daily ladder journal); transition_32_33_bundles.json (four causal pinned snapshots). Quotes are sampled, not a complete tick stream. All times below Singapore.

12:36:15 YES32 bid/ask .55/.66; YES33 .27/.31. 13:06:05 YES32 .52/.63; YES33 .34/.47. 13:16:05 YES32 .42/.65; YES33 .29/.49. 13:21:08 YES32 .34/.45; YES33 .38/.63 (wide spreads). 13:26:08 YES32 .30/.48; YES33 .51/.68: full bid/ask ranges now ordered in favor of YES33. 13:36:08 YES32 .25/.33; YES33 .63/.74. 13:56:05 YES32 .34/.49; YES33 .49/.65. 14:01:16 YES32 no bid/.01; YES33 .97/.99. Thus a repricing toward 33 was visible roughly 34 minutes before the 14:00 observation; final near-certainty transition is only bracketed between 13:56:05 and 14:01:16 by this archive. It cannot be timed to the second or proven ahead of publication. Earlier 11:31 atomic snapshot favored YES33 by quotes (.48/.55 versus YES32 .38/.45), followed by reversal; this was not a single monotonic move.

At 13:02:43 atomic snapshot: current reached32, final-distribution P32=.43178673, P33=.48907252; YES33 ask .65 at that instant. Transition next-reached probability .48368790, negative recorded net value, no positive entry edge on that book. At 13:06 a different sampled book offered .47, but using the older model against it is not a proven causal profitable strategy after fees, depth and latency. Historical 31-cent quote → later 97-cent bid identifies a research window, not captured profit. Morning final forecast P33=.118 at09:04 and .293 at11:31 also means the model did not consistently lead the market.

## Follow-up: weather explanation and stale context limitation

weather_before_33.json preserves four pinned weather/peak snapshots. Reached progression: 09:00 30C, 11:30 31C, 13:00 32C, 14:00 33C. At13:02 the peak-window module showed12:00–15:00, median13:30; this is the module's forecast, not validated proof of physical peak time. Another degree remained a plausible scenario before the predicted window ended. Archived aviation context reports BKN, wind120deg/9kt and dewpoint25C with no listed phenomena, but its observation timestamp at13:02 is11:30 and temperature31C. At14:01 context still references13:00/32C. Therefore fresh reached triggers coexisted with lagged detailed aviation context. Do not claim these older wind/cloud records describe13:26 conditions, no rain occurred, or explain trader behavior. No contemporaneous satellite/radar or participant signal evidence was inspected. Market quotes before14:00 showed uncertainty, not foreknowledge: YES33 bid/ask .51/.68 at13:26 and .49/.65 at13:56. Near-certainty .97/.99 is documented only after14:00 observation. Hypothesis: continued heating within expected peak window drove anticipatory pricing; not proven causal attribution.

## Screenshot follow-up: buying NO32 before the collapse

User screenshot shows YES32 falling to below1%; graph timezone/capture timestamp unknown and not used to assign precise times. Actual archived NO32 quotes in no32_quotes.json (72 rows):12:36 bid/ask .34/.45;12:41 .30/.36 with exactly5 shares at .36 then10 at .47;13:06 .37/.48 with12.7 shares at .48;13:26 .52/.70;13:56 .51/.66;14:01 .99/no ask. Singapore times. These establish displayed purchase liquidity before collapse, not actual exchange fills. Archived $1 fill simulation produces fewer than5 shares and must not be treated as a valid minimum-sized order. Example5 shares at12:41 costs$1.80 before fees, eventual NO payout$5, hindsight gross gain$3.20; simulated entry fee at existing .05*p*(1-p)*shares is$.0576. This is counterfactual, not earned PnL. Same-time validated weather probability at12:41 not reconstructed. At13:02 final P32=.43178673 implies model NO32=.56821327, but using this at13:06 .48 ask is a lagged-snapshot hypothesis, not a proven accepted causal decision. NO32 pays for any final bucket other than32, unlike YES33; after reached32, it still requires authoritative source/rounding compatibility before reducing interpretation to further warming. Existing main position was YES31; this review does not prove another owner entered NO32.
