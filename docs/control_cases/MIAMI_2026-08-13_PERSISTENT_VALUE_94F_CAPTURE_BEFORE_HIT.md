# Miami 2026-08-13 — persistent-value capture of 94–95°F before the hit

## Verdict

- **PROVEN:** the experimental paper laboratory bought the exact `YES 94–95°F` token at an executable 18¢ average ask at `2026-08-13T06:25:34Z` (`02:25:34` Miami), roughly 10 h 28 min before KMIA first printed 94°F.
- **PROVEN:** the entry met the five-share minimum: $1 bought 5.5556 shares; the separately simulated $10 order was fully filled at 18.3847¢.
- **PROVEN:** TP25, TP50 and TP90 were all reached with positive after-cost paper PnL. The HOLD lane later had an executable 99.1¢ bid and positive after-cost mark.
- **PARTIAL:** the screenshot and the exact-station provisional maximum strongly support 94–95°F, but the official Polymarket closeout is still pending. This is not yet an officially settled win.
- **PROVEN:** the strict calibrated selector did not approve the entry. The position belongs to the experimental forward cohort, not to the strict selector and not to live trading.

## Contract identity

| Field | Value |
|---|---|
| Market | Highest temperature in Miami on Aug 13, 2026 |
| Settlement station | KMIA |
| Native unit | °F |
| Exact token | YES 94–95°F |
| Token id | `46176377836821573523129112270545380021693972273125542309495531127774139655372` |
| First screenshot | captured approximately `2026-08-13T17:36:29Z` / `13:36:29 EDT` |
| First screenshot SHA-256 | `a2f1224640818f84a6948cdbec8e00d8f59578c7e7704dcec5fe2b1417e16803` |
| Follow-up screenshots | captured `2026-08-13T20:55:15Z` and `20:55:33Z` / `16:55 EDT` |
| Follow-up SHA-256 | `83ab9590c0f7f92ba4d310e3ebfca3a36d0f61f43fd2d34472300b969698c3d8`; `7519c41d1b080e1923d4a7c2d137f667c90cd669b64e35ac33fdb36c70dd52bf` |

The older KMIA Aug 11 and Aug 12 YES94 positions are different event/token identities. Their losses must not be attributed to this Aug 13 case.

## Causal timeline

All market times below are UTC and Miami local time (EDT, UTC−4). The Polymarket graph timezone is not proven by the screenshot and is not used as a causal clock.

| UTC | Miami | Evidence available at that moment |
|---|---:|---|
| 06:25:34 | 02:25:34 | Experimental `PERSISTENT_VALUE_TOP2` entry: bid 17¢, ask/VWAP 18¢, model probability 27.1511%, $1 fully filled for 5.5556 shares. |
| 11:03 | 07:03 | Book still cheap: bid 9¢, ask 11¢; station maximum 81°F. |
| 12:43 | 08:43 | KMIA maximum 84°F; bid 9¢, ask 14¢. |
| 14:03 | 10:03 | Ask 20¢; this was the last observed $1 snapshot still meeting the five-share minimum exactly. |
| 15:01 | 11:01 | TP25 lane exits at 25¢ bid. |
| 15:11 | 11:11 | TP50 lane exits at 30¢ bid. |
| 16:33 | 12:33 | Station maximum 92°F; bid 26¢, ask 30¢. |
| 16:53 | 12:53 | KMIA records 94°F. Same-minute market snapshot is bid 36¢ / ask 46¢ but still carries the preceding 92°F receipt. |
| 16:55:56 | 12:55:56 | TP90 lane exits at 41¢ bid. |
| 17:00:08 | 13:00:08 | Collector first sees the exact KMIA 94°F observation. |
| 17:03 | 13:03 | Market reprices to bid 76¢ / ask 87¢ with the 94°F receipt present. |
| 17:33 | 13:33 | Bid 91¢ / ask 94¢. |
| 17:36 | 13:36 | Screenshot shows 94–95°F at 94%; HOLD lane has an executable 93¢ bid. |
| 20:55 | 16:55 | Follow-up screenshots show 94–95°F at 99.5% and the former 92–93°F leader below 1%; canonical book proves 99.1¢ bid for the full original YES94–95°F position. |

This ordering matters: the trade was not created after the vertical line. It was already in the paper ledger before sunrise and before the physical 94°F observation.

## Execution and PnL

One underlying opportunity was mirrored across alternative exit policies. These rows must **not** be added together as independent profits.

| Policy | Exit/mark | After-cost result on the $1 lane |
|---|---:|---:|
| TP25 | 25¢ bid at 15:01Z | +$0.29581 realized paper PnL |
| TP50 | 30¢ bid at 15:11Z | +$0.56734 realized paper PnL |
| TP90 | 41¢ bid at 16:55:56Z | +$1.16959 realized paper PnL |
| HOLD_OFFICIAL | 99.1¢ executable bid at 20:55:55Z | +$4.46208 open executable mark; official settlement pending |
| SPLIT 50/25/25 | half sold at 25¢, quarter at 41¢, quarter retained | +$1.46720 combined current paper PnL in state; not fully realized |

The $10 execution simulation was also fully filled. It reported approximately +$2.68 at TP25, +$3.13 at TP50, +$10.21 at TP90, and +$43.45619 at the later 99.0735¢ executable HOLD mark. These are simulations, not real orders or cash profit.

## Follow-up evidence at the near-final reprice

- **Observed / high:** 94–95°F is displayed at 99.5%; 96–97°F, 98–99°F and the low tail are below 1%.
- **Observed / high:** the separate 92–93°F chart stayed near 65–70% for most of the visible history and then collapsed vertically below 1% around the same late transition.
- **Corroborated / high:** the canonical paper book at `2026-08-13T20:55:55Z` has best bid 99.1¢ and a full-position after-cost PnL of +$4.46207556 for the Aug 13 `PERSISTENT_VALUE_TOP2` entry.
- **Unknown:** the screenshot has no exact graph cursor and cannot prove which observation caused the vertical move.
- **Pending:** the latest retained official passport still says the KMIA station day was not yet due for closeout. Displayed 99.5% remains a market estimate, not official settlement.

## Why the strict selector said no

The calibrated selector evaluated the same 18¢ candidate but kept it `OBSERVATION_ONLY`:

- raw model probability: 27.151%;
- break-even probability after the entry contract: 18.738%;
- historical signal-family sample: 4 wins / 49 losses;
- posterior probability: 8.333%;
- conservative lower probability: 4.069%;
- blockers: conservative edge below floor, family not tail-eligible, tail ask above cap, and posterior edge below floor.

That rejection is logically consistent with the historical cohort. Miami is strong positive evidence for the experimental hypothesis, but one winner does not invalidate the selector's 53-sample warning or prove a stable live edge.

## What was captured, missed, and duplicated

- **Captured:** the exact future winning bucket, early enough for both $1 and $10 paper execution.
- **Captured:** three profitable executable exits and a much larger later HOLD mark.
- **Not captured by strict lane:** no strict monetary selection and no real order.
- **Still unproven:** official market resolution.
- **Duplicate trigger risk:** the laboratory also contains an older Aug 12 trigger for the same Aug 13 token. Strategy labels and exit policies sharing the same token/station-day must be deduplicated before portfolio PnL is reported.
- **Late jump observers:** after the station maximum advanced, jump/lifecycle layers saw the token only at much higher prices and often below the exchange minimum size. They could not reproduce the early 18¢ fill.

## Alternative explanations checked

1. **Post-hoc graph reading:** contradicted by the timestamped 02:25 local paper entry.
2. **Wrong day or inherited position:** contradicted by the exact Aug 13 token id; Aug 11/12 positions are separate events.
3. **Unexecutable $1 price:** contradicted at entry by 5.5556 shares versus a five-share minimum.
4. **Pure settlement-source front-run:** unsupported; the entry preceded the 94°F receipt by more than ten hours and came from the forecast-value signal.
5. **Official winner already known:** contradicted; closeout remains pending.

## Three edges

### Weather edge

The early run-matched forecast put meaningful mass on 94–95°F while the physical maximum was still far below it. That is the source of the early opportunity, not a late reached-bucket rule.

### Timing edge

The valuable window existed many hours before the final station jump. Waiting for 94°F would have moved the ask from 18¢ to roughly 46–87¢ and made a fixed $1 order fail the five-share minimum.

### Execution edge

The early book supported the intended stake and multiple exit styles. The later screenshot alone does not prove that; the archived ladder does.

## Comparison with prior controls

- Stronger than San Francisco Aug 11 and Atlanta Aug 12: those correct receivers were reconstructed as missed/counterfactual opportunities; Miami has an actual timestamped paper position.
- Stronger execution proof than Madrid Aug 13: Madrid's $1 paper entry did not preserve the exchange minimum, while Miami did and also supported the $10 simulation.
- Similar to Shenzhen Aug 12: both support the `PERSISTENT_VALUE` family, but Miami must still survive official closeout and larger independent samples.

## Repair interpretation and next test

This case says the early forecast-value laboratory is capable of finding the exact bucket before the market. It does **not** justify loosening the strict selector today.

The honest forward test is:

1. wait for the official Aug 13 closeout;
2. deduplicate all same-token triggers and alternative exits;
3. compare TP25, TP50, TP90, SPLIT and HOLD on one common opportunity ledger;
4. keep the early-entry cohort separate from reached-bucket/jump cohorts;
5. promote only if an independent official cohort remains positive after fees, spread, minimum order and loss cases.

## Learning fingerprint

`KMIA|2026-08-13|YES94-95F|PERSISTENT_VALUE_TOP2|early_executable_18c|min5_met|physical_hit_plus10h28m|official_pending|strict_selector_observation_only|dedup_required`
