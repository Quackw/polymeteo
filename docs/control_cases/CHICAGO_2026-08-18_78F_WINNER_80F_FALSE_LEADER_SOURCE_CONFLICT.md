# Chicago 2026-08-18 — displayed 78–79°F winner, 80–81°F false leader, source conflict

## Verdict

Claim under test: Polymeteo causally and executably captured a low YES entry on the eventual 78–79°F winner before the repricing.

**UNPROVEN.** The screenshots and current Polymarket page prove the displayed rotation, but the project has no causal low-price 78–79°F book receipt and no accepted paper position in that bucket. The first proven executable 78–79°F quote was already about 99.9¢.

## What happened

- The 80–81°F contract spent much of the visible history around 20–65% and then collapsed to 0%.
- The 78–79°F line was cheap late, then rose in several steps to 100%.
- Polymarket currently displays 78–79°F at 100% and 80–81°F below 1%.
- The binding rule names Weather Underground `Daily Observations` for Chicago O'Hare `KORD`. A generated context paragraph on the page incorrectly mentions Midway/KMDW and is not evidence.

## What Polymeteo actually did

- At 06:16:46Z it opened an experimental, non-decision-influencing YES position on 72–73°F for $0.021. This is not the winning move and its latest mark is `NO_EVIDENCE`.
- At 13:54:43Z it produced an executable 76–77°F station-jump candidate around 3.03¢, but Unified Lifecycle v2 recorded `REJECTED`.
- At 23:55:57Z it could fill $1 of 78–79°F, but the ask was already 99.9¢. That proves only a late executable quote, not the profitable window.
- There is no accepted 78–79°F paper position, no realized paper TP and no open executable mark for that bucket.

## Source integrity

The market display and local weather sources do not yet agree cleanly:

- Polymarket display: 78–79°F at 100%.
- `wu_fast_current`: provisional 81°F, `history_missing`.
- US official-source snapshot: 27.0°C maximum, but `verification_ready=false`.

Therefore official settlement remains `pending` and quarantined by the documented source conflict until the exact WU KORD Daily Observations series after the next-day datapoint is captured. No source is allowed to silently replace the settlement station or rule.

## Comparison with Chicago 2026-08-11

Both reviewed KORD cases contain a Daily Summary / station-observation disagreement. This is a selected 2-case recurrence, not a city-wide base rate. August 11 showed the model overweighting hotter buckets while the central 80–81°F receiver won. August 18 is different: the displayed winner is 78–79°F, 80–81°F became a false leader, and the missing evidence is the causal replacement into the lower winning range.

## Learning and forward test

Do not change the formula from this screenshot. Preserve this as a source-alignment and replacement-handoff control case. A forward pass requires, in one generation:

1. exact KORD Daily Observations and native-F bucket mapping;
2. timestamped 78–79°F bid/ask, depth, minimum size, fees and $1/minimum-share VWAP before the move;
3. explicit invalidation of the old leader/candidate;
4. exactly one canonical paper owner for the replacement bucket;
5. TP25/50/90 tracking separated from official settlement and mark-to-market.

Live trading, orders, risk and Telegram remain unchanged and disabled.
