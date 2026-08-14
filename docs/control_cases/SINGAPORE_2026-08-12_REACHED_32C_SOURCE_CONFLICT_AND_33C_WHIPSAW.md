# Singapore / WSSS — 2026-08-12 reached 32°C, source conflict and 33°C whipsaw

Paper/shadow forensics only. No live trade, order, risk, Telegram or production
formula change is authorized by this case.

## Что проверяем

**Claim:** Polymeteo could realistically capture the decisive YES 32°C reversal
below 8¢ before the displayed move, but its laboratory then opened a causally
contradictory YES 33°C while the same station/date still had max 32°C and
cooling evidence.

**Verdict: PROVEN** for the paper entries, executable books, five-minute move
and contradictory re-entry. **Official outcome remains PARTIAL**: the screenshot
shows 32°C at 97%, but formal WU/Polymarket resolution was not yet available.

Largest gap: the Polymarket graph timezone and exact cursor times are not shown;
therefore only book-journal timestamps, not every visible wiggle, are graded as
executable.

## Доказательства

| Source | What it establishes | Grade |
|---|---|---|
| Screenshot SHA256 `ee5a8cefc35c4fce8c948c4f02f975b3608c83cae274c80e7b0db95dd76a3457`, captured 2026-08-12 09:29:29Z | 32°C displayed 97%, 33°C 4.4%, repeated visible crossings | Observed, high for displayed state; no fill proof |
| Server68 laboratory state, updated 09:26:28Z | Real paper entries and exit-policy observations | Corroborated, high |
| Temperature-ladder journal, WSSS exact YES books | Bid/ask, depth and $1 fills at each five-minute generation | Corroborated, high |
| Atomic passport generation captured 09:25:55Z | Operational max 32°C, WU exact intraday proof, aviation 32°C, open history max 33°C conflict | Corroborated, high |
| Peak timing state, updated 09:28:23Z | Expected window, cooling/heating layer and first sustained repricings | Corroborated, medium-high |
| Official closeout state, generated 09:22:08Z | Formal result not yet due | Corroborated, high |

Material conflict is preserved: exact WU intraday and aviation support 32°C,
while the open WU daily summary reports 33°C. The weather source contract says
`operational_fast_available_history_conflict`, but the top atomic event still
reports `source_status=complete`.

## Что происходило

All station-local times are Asia/Singapore (UTC+8).

| Local / UTC | Knowable then | Executable market | Polymeteo action | Evidence |
|---|---|---|---|---|
| 13:00 / 05:00Z | Exact WU observation reaches 32°C; first receipt at 13:20 | Books still broadly favor 32/33 uncertainty | No audited decisive entry yet | Corroborated |
| 14:20 / 06:20Z | Operational max still 32°C | YES33 bid/ask 60/63¢; YES32 35/41¢ | Timing state records first sustained 33 repricing | Corroborated |
| 14:50–14:55 / 06:50–06:55Z | Max 32°C, physical 33°C not proven | YES33 rises to 66–70¢; YES32 falls to 25–33¢ | Observation only | Corroborated |
| **15:00 / 07:00Z** | max/current 32°C, `EXPECTED_PEAK_WINDOW`, `COOLING_STARTED`, model mean 30.298°C | **YES32 bid/ask 3/7¢; $1 VWAP 7.4074¢, 13.5 shares, ask depth $1,026.86**. NO33 executable near 9¢ | Four lab families open the same YES32 exposure; adjacent-exclusion opens NO33 | Corroborated, high |
| **15:05 / 07:05Z** | No later outcome needed | YES32 bid 58¢ | Split policies sell 75%; this proves the reversal was captured before repricing | Corroborated, high |
| 15:35 / 07:35Z | Still max 32°C and cooling; source conflict unresolved; P33 49.04% | YES33 bid/ask 11/14¢, $1 fully filled, deep ask book | Persistent-value/modal-next open contradictory YES33 | Corroborated, high |
| 15:45 / 07:45Z | Same physical state | YES33 bid 34¢ | Split policy sells 75%, rescuing this paper lane; full hold later loses | Corroborated, high |
| 17:25 / 09:25Z | operational and aviation max 32°C; open history max 33°C | YES32 bid 96¢; YES33 bid 1.7¢; NO33 bid 92.2¢ | YES32 full-hold equivalent +$11.558; NO33 +$9.159; contradictory YES33 full hold -$0.928 | Corroborated, high; not official PnL |
| 17:29 / 09:29Z | Same unresolved source conflict | Screenshot displays 32°C 97%, 33°C 4.4% | No official grade yet | Observed |

The laboratory has 24 policy positions for WSSS, but they collapse to nine
unique entry groups. Multiple exit-policy mirrors must not be added as
independent trades.

## Альтернативные объяснения

1. **Real information disagreement plus fast repricing — strongest.** Exact
   intraday/aviation max 32°C disagreed with the open daily-summary 33°C; the
   executable books really crossed several times.
2. **Thin-book or chart artifact — weakened.** Five-minute book captures show
   two-sided executable quotes and substantial depth. Not every one-second graph
   spike is proven, but the major 32/33 transitions are.
3. **A real but unlisted 33°C observation — still possible.** It would explain
   the daily-summary 33°C, but no causal exact-station receipt proving 33°C was
   present at the 15:35 YES33 entry.
4. **Stale UI — unlikely for the main conclusion.** The screenshot alone could
   be stale, but server-side books independently reproduce the direction and
   timing.

## Три преимущества

| Edge | Present? | Evidence | Failure point |
|---|---|---|---|
| Weather | **yes for reached 32 / NO33; no for later YES33** | max/current 32°C, cooling, model mean 30.298°C | unconditional P33≈49% was trusted despite no physical 33 proof |
| Timing | **yes** | YES32 bought before 7.41¢→58¢ in five minutes | strict selector did not promote the signal |
| Execution | **yes for $1 paper size** | exact VWAP, shares, fee, depth and later bids | larger size requires its own replay; policy mirrors overlap |

## Что взяли и упустили

| Candidate | Status | Bounded accounting |
|---|---|---|
| YES32 at 15:00 | **captured and executable** | $1 notional at 7.4074¢ plus fee; bid 58¢ after five minutes; latest full-hold-equivalent paper PnL +$11.558; split-policy PnL +$7.936 |
| NO33 at 15:00 | **captured and executable** | $1 notional near 9¢; latest full-hold-equivalent paper PnL +$9.159 |
| YES33 at 15:35 | **captured and executable, but causally contradictory** | $1 at 14¢; full hold later -$0.928; the split policy happened to preserve +$0.747 by selling 75% at 34¢ |
| Earlier graph oscillations | directionally visible | sampled five-minute books confirm major switches, but unseen intra-generation fills remain unproven |
| Selector-v2 action | **seen and filtered** | selector rejected YES32 because family lower bounds/sample sizes were weak; it opened no WSSS exposure |

The positive marks are paper liquidation estimates, not realized cash and not
official settlement. The correct YES32 result is real evidence of timing and
execution quality, but one winner cannot validate the strategy family.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `singapore-2026-08-12-reached-32c-source-conflict-and-33c-whipsaw`
- `station_icao`: `WSSS`
- `market_date`: `2026-08-12`
- `weather_regime`: humid tropical peak / cooling plateau
- `information_trigger`: exact 32°C high-water plus unresolved daily-summary 33°C
- `failure_layer`: evidence integrity + signal/portfolio coherence
- `failure_mode`: source conflict falsely coexists with top-level complete; mutually contradictory YES33 and NO33 exposures
- `opportunity_status`: reached-bucket captured; hotter re-entry captured but wrong-process
- `weather_edge`: yes for 32/NO33, no for later YES33
- `timing_edge`: yes
- `execution_edge`: yes at audited $1 size
- `evidence_grade`: confirmed for process; official result partial
- `repair_hypothesis`: conflict-aware reached-bucket priority plus same-event exposure coherence
- `repair_test_status`: failed for the 2026-08-04 source-conflict requirements

Closest prior cases:

- `Singapore/WSSS 2026-08-04`: the same v1/intraday 32°C versus daily-summary
  33°C conflict. This is **2 matching source-conflict cases / 2 reviewed WSSS
  dates with detailed evidence**.
- `Tokyo 2026-08-12` and `Shanghai 2026-08-12`: correct reached-bucket entry
  followed by an unjustified hotter-bucket re-entry. This is a recurring
  three-case mechanism cohort, not just a Singapore anomaly.
- `São Paulo 2026-08-11`: counterexample showing the reached-bucket plus cooling
  rule can work cleanly and TP90 can preserve most of the move.

Safeguards to preserve: exact token identity, $1 VWAP, order-minimum, fees,
depth, fresh receipt time, and strict selector calibration gates. The repair
must not turn every graph oscillation into an entry.

## Проверка прежнего исправления

The 2026-08-04 Singapore case required:

1. preserving intraday and daily-summary maxima separately — **supported**;
2. emitting the source conflict — **supported inside the weather contract**;
3. never reporting source complete during disagreement — **failed at the
   top-level atomic event**;
4. not selecting cheap 33°C without causal source agreement — **failed in the
   laboratory at 15:35**.

Therefore the prior repair is not safely closed. This case is forward evidence
that the remaining boundary is architectural, not a missing screenshot.

## Следующий честный тест

Do not change production thresholds from this one case. Add a paper/shadow
cohort with these invariants:

1. `source_status` cannot be `complete` when exact intraday, aviation and open
   daily-summary maxima disagree.
2. If NO33 is active because max32 + cooling are proven, a YES33 entry is blocked
   until a new causal 33°C receipt or an explicit conflict-resolution event.
3. Reached YES32/NO33 remain independently scoreable; the guard must not erase
   the successful reached-bucket opportunity.
4. Score at least 20 forward source-conflict or reached-plus-one candidates;
   compare official outcomes, full hold, TP25/50/90, and no-trade.

Success: zero contradictory same-token exposures without new causal evidence,
no false `complete`, and no reduction in captured reached-bucket winners.
Rollback/stop: any guard suppresses a newly proven degree after a genuine new
station receipt, or increases official loss versus the unchanged laboratory.

## Статус

`confirmed process / official outcome pending`

Remaining evidence: next-day WU final point, formal market settlement, exact
graph timezone, and larger-size executable replay.
