# São Paulo 2026-08-14 — Cycle 4 captured 26°C, then reopened 27°C after the lock

## Bottom line

Cycle 4 did the difficult part correctly: it bought YES 26°C at a minimum-order-compliant $1 VWAP of 7¢ at 13:05 São Paulo time, before the physical 25→26 transition and before the market's vertical reprice. All three frozen full-position paper exits were profitable. This is **PROVEN** as an executable paper capture, but the displayed 99.5% is not an official settlement.

The same station-day also exposes a serious portfolio leak. At 17:05 local, after the market already displayed 26°C near 99.5% and the exact authorized maximum was 26°C, Cycle 4 opened a new YES 27°C position at about 0.538¢. Its last retained mark was -$0.8731. This late upper-tail re-entry is **PROVEN** and partially gives back the earlier win.

No live order was sent.

## Claim under test

> Cycle 4 realistically entered YES 26°C before the final 25→26 reprice.

Verdict: **PROVEN for paper entry, executable size and paper TP; PARTIAL for final economic result; NO_EVIDENCE for official settlement.**

## Identity and evidence

- Event: `highest-temperature-in-sao-paulo-on-august-14-2026`
- Settlement station: `SBGR`
- Station timezone: `America/Sao_Paulo` (UTC-3 on the review date)
- Native market unit: Celsius
- Bucket rule: nearest integer, exact-degree buckets plus tails
- Exact roster: `≤21, 22, 23, 24, 25, 26, 27, 28, 29, 30, ≥31`
- Screenshot capture times from file mtimes: 2026-08-14 20:02:11Z and 20:02:27Z (17:02 local)
- Full-market screenshot SHA-256: `41895facf4d4da1a7197994f215f10bb1dfb58d92bdfd04dd8e65468b2acc790`
- YES 25°C screenshot SHA-256: `f1660bb4ecb505f3aa5a47d268dc273f59991ead23c92c1614e063ae4678d7ea`
- Primary retained runtime evidence: temperature ladder books, Cycle 4 state, station-max-jump cohort, pre-reached and terminal-receiver shadows, official closeout state.

The screenshots show 26°C at 99.5% and YES 25°C collapsing from a late peak near 90% to 0%. They prove the displayed market state, not official resolution or causal executability by themselves.

## Causal timeline

All local times below are São Paulo time.

| Local time | UTC | Weather / market / system event | Evidence grade |
|---|---|---|---|
| 12:28:57 | 15:28:57Z | Fast operational maximum reached 24°C. | PARTIAL: movement source, not settlement authority |
| 13:05:36 | 16:05:36Z | Cycle 4 opened YES 26°C via `PERSISTENT_VALUE_TOP2`. Authorized and operational maximum were both 24°C; authority receipt was GREEN and fast-source decision influence was false. | PROVEN |
| 13:05:36 | 16:05:36Z | YES 26°C book was 3¢/7¢. The $1 paper buy fully filled at 7¢ for 14.2857 shares; minimum five shares passed. Model probability was 27.33%. Total after-fee cost was $1.0465. | PROVEN |
| 13:58:56 | 16:58:56Z | Fast source first showed maximum 25°C. | PARTIAL |
| 14:04:45–14:04:57 | 17:04:45–17:04:57Z | Station-jump shadow saw the 25°C transition. YES 25°C was already about 94¢ and below minimum size; next-degree YES 26°C was still executable at a $1 VWAP of 7.826¢ for 12.78 shares. | PROVEN shadow capture |
| 14:30:55 | 17:30:55Z | Alternative TP25 lane closed the full YES 26°C paper position for +$0.5031. | PROVEN realized paper TP |
| 14:36:03 | 17:36:03Z | Alternative TP50 lane closed for +$0.8675. | PROVEN realized paper TP |
| 14:41:00 | 17:41:00Z | Alternative TP90 lane closed for +$1.5559. | PROVEN realized paper TP |
| 15:00:42 | 18:00:42Z | YES 26°C repriced vertically to 93¢/98¢. At $1, only about 1.02 shares were available, below the five-share minimum. YES 25°C simultaneously collapsed to about 1¢. | PROVEN |
| 15:18:51 | 18:18:51Z | Fast operational source first showed maximum 26°C, after the market had repriced. | PROVEN timing; not official settlement |
| 17:02 | 20:02Z | User screenshots show 26°C at 99.5% and YES 25°C at 0%. | PROVEN displayed state only |
| 17:05:37 | 20:05:37Z | After the screenshots, Cycle 4 opened a new YES 27°C group. Exact authority was GREEN at 26°C, yet the model assigned 43.26% to 27°C. Fill was 0.5378¢ for 185.93 shares; total cost $1.0497. | PROVEN adverse re-entry |
| 17:07:16 | 20:07:16Z | Official closeout remained `NO_EVIDENCE`: station day registered, closeout not due, official maximum null. | PROVEN pending status |
| 17:11:17 | 20:11:17Z | YES 26°C HOLD mark was +$13.1642; YES 27°C latest mark was -$0.8731. | PROVEN open marks, not realized settlement |

## What the system saw and why it entered

The successful 26°C entry was not a reaction to the final vertical candle. It came almost two hours earlier from the frozen Cycle 4 forecast/value selector:

- exact station/date/token identity matched SBGR / 2026-08-14 / YES 26°C;
- source authority was GREEN at maximum 24°C;
- fast source did not authorize the decision;
- model probability 27.33% exceeded the executable 7¢ ask by a wide after-cost margin;
- the $1 book produced 14.29 shares, safely above the five-share minimum.

The later station-jump shadow independently saw the next-degree transition while 26°C was still cheap. Therefore the system did see the practical 25→26 flip setup; this was not reconstructed only from the final chart.

The bad 27°C entry is a different mechanism. Once 26°C was already exact-authorized and nearly locked by the market, the probability surface still placed 43.26% on the next upper degree. `PERSISTENT_VALUE_TOP2` treated the tiny 27°C price as value and reopened upper-tail risk. The authority layer validated source identity and the reached 26°C fact, but it did not prohibit a late adjacent-upper forecast entry. That is the gap.

## Executability and the apparent “delay”

There were two distinct timing edges:

1. Forecast/value edge: Cycle 4 bought 26°C at 7¢ at 13:05 local, before either the 25°C or 26°C operational print. This is the strongest evidence in the case.
2. Transition edge: after the 25°C print, YES 26°C remained executable around 7.83¢ at 14:05 local. The market did not jump to 93–98¢ until 15:00 local.

The fast source did not show 26°C until 15:18 local, after the market repriced. Therefore this case does not prove a profitable source-publication delay for 26°C. It proves a forecast/value lead and a next-degree window after 25°C. Timestamped book depth confirms that both paper entries were executable at $1 scale before the move.

## Economics — do not add overlapping lanes

The first Cycle 4 group, YES 26°C, had $1.0465 capital. Its exit policies are alternatives:

- official settlement: **NO_EVIDENCE / pending**;
- realized paper TP25: **+$0.5031**;
- realized paper TP50: **+$0.8675**;
- realized paper TP90: **+$1.5559**;
- open HOLD mark: **+$13.1642**;
- open SPLIT mark: **+$3.9561**.

After the screenshot, YES 27°C added $1.0497 of separate token exposure. Total unique Cycle 4 capital for the station-day became **$2.0962**. Its latest open mark was **-$0.8731**.

For a same-policy research view, combining the realized YES 26°C lane with the latest YES 27°C open mark gives:

- TP25 + open 27 mark: **-$0.3700**;
- TP50 + open 27 mark: **-$0.0056**;
- TP90 + open 27 mark: **+$0.6828**;
- HOLD marks: **+$12.2911**;
- SPLIT + open 27 mark: **+$3.0830**.

These are not official PnL and the TP rows mix a realized alternative with a later open mark. They are shown only to expose how much of the first win the late re-entry can consume.

Winner concentration is extreme: all positive São Paulo Cycle 4 result comes from the single YES 26°C group. Removing that largest winner leaves only the YES 27°C mark, **-$0.8731**. One city cannot establish profitability.

## Alternative explanations

- **The final chart only looks tradable in hindsight.** Rejected for the 26°C entry: causal books and a persisted paper receipt show a fill at 7¢ with 14.29 shares before the move.
- **The model merely followed the 25°C market leader.** Rejected: Cycle 4 held 26°C, not 25°C, and entered before the 25°C peak.
- **The 27°C entry was justified because another degree remained possible.** Still a hypothesis, not an excuse. The entry was causally executable, but its 43.26% probability conflicts strongly with exact-authorized 26°C, late-day phase and the market lock. Official settlement remains pending, so the ultimate 27°C outcome is not yet known.
- **Fast source supplied the winning signal.** Rejected for the main 26°C entry: its persisted receipt explicitly records no fast-source decision influence.

## Cross-case learning

This case supports the earlier São Paulo 2026-08-11 evidence that exact/reached buckets can be captured and profitably managed through TP25/50/90. It also gives a cleaner early-winner example: 26°C was selected before the physical hit.

The adjacent-upper problem is recurrent, not unique. Reviewed Seoul, Hong Kong, Wuhan and Cape Town cases all contained exposure above the later displayed winner. São Paulo is better than those cases on winner capture because it owned 26°C, but it repeats the portfolio leak by reopening 27°C after the lock. Across these five named controls, 5/5 contain adjacent-upper exposure; that denominator is a control-case recurrence count, not a profitability estimate.

## Repair test and forward-only action

Current verdicts:

- Cycle 4 early exact-bucket value capture: **SUPPORTED, not promoted**.
- Minimum-order and book-depth execution guard: **SUPPORTED, keep**.
- Settlement station/date/unit/source identity guard: **SUPPORTED, keep**.
- Pre-reached next-degree shadow: **not credited in this case**; no qualifying SBGR opportunity is present in its frozen state.
- Terminal reached receiver: **not fairly tested** because its upstream settlement-authorized reached bucket was missing/NO_EVIDENCE during the relevant window.
- Portfolio protection after an exact late lock: **WEAKENED / repair needed**.

Forward-only repair hypothesis: a separate `POST_LOCK_UPPER_REENTRY_GUARD` shadow, with a new activation boundary, should observe or quarantine new `+1` degree entries when all of the following are causally present:

1. exact settlement-authorized maximum equals the market's dominant bucket;
2. the event is at or after the expected-peak window;
3. the dominant bucket is already locked by executable market evidence;
4. no fresh, authority-safe heating evidence proves continued advance.

It must not rewrite this cohort, cancel the existing 27°C paper record, weaken settlement authority, or block the earlier pre-reached 25→26 trade. The test question is whether it reduces late adjacent-upper losses without suppressing genuinely causal next-degree flips before the lock.

## Profit meaning

For entries, this case proves that the model can buy the correct next winner cheaply and with real minimum size before a reversal. For exits, TP25/50/90 all made money, while HOLD preserved the much larger move. For profit, the result is promising but not clean: a late 27°C re-entry can erase TP25 and almost all TP50. The next gain is therefore not a looser entry filter; it is preventing the system from reopening upper-tail risk after the correct bucket is already exact-authorized and locked.
