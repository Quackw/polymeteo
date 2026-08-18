# Manila 2026-08-18 — transient 28°C, missed final 29°C, wrong 30°C lock

## Verdict

**CONTRADICTED** for the claim that Polymeteo causally captured either the transient YES 28°C move or the eventual YES 29°C winner before repricing.

The system observed the station progression and retained executable paper books, but its selector skipped the exact reached/winning buckets. At the 28°C jump it bought YES 30°C; at the 29°C jump it added NO 29°C, YES 30°C, and YES 31°C. No YES 28°C or YES 29°C paper position was created.

Official settlement remains pending. The 29°C at 99% is a market display, not official settlement.

## Evidence boundary

- Market: Manila highest temperature on 2026-08-18.
- Settlement station: RPLL, Asia/Manila, Celsius exact-degree buckets.
- Screenshot captures:
  - `2026-08-18T06:51:54Z`, SHA-256 `2e56a5202a1d962d9926349f6fe894ecdfc099e2a5566bbb6c4c36b97b87cef4`.
  - `2026-08-18T06:52:13Z`, SHA-256 `467720d724c2920b841ab65801a4349b20ce45676adf711e971dcaf7ab0c9adf`.
- The screenshots show 29°C at 99%, 31°C at 1.5%, and the selected YES 28°C contract below 1% after a displayed late peak near 60%.
- Retained WU observations prove 25°C through 08:00 local, 26°C at 09:00, 27°C at 10:00–11:00, and 28°C at 12:00.
- Operational jump state later recorded a 29°C running maximum. The exact provenance/arrival path for that 29°C observation is not identical to the retained WU extract reviewed here, so settlement authority for 29°C is not silently inferred.

## Causal timeline

All UTC times below; Manila local time is UTC+8.

- `2026-08-17T16:45Z`: station jump to 25°C. Broad paper receipts covered YES 25°C/26°C/27°C.
- `2026-08-17T23:24Z`: jump to 26°C; quote captured at `23:28:46Z`, including YES 26°C around 8.94¢.
- `2026-08-18T04:00Z`: retained settlement-station observation reached 28°C.
- `2026-08-18T04:14Z`: operational jump from 27°C to 28°C; quote captured at `04:22:41Z`. The selector created YES 30°C near 10¢ and did not create YES 28°C.
- `2026-08-18T05:24:17Z`: operational jump from 28°C to 29°C; quote captured at `05:25:52Z`. The selector created NO 29°C near 10¢, YES 30°C near 9¢, and YES 31°C near 2¢. It did not create YES 29°C.
- `2026-08-18T06:13:15Z`: lag-receiver v2 activation boundary. It occurred about 49 minutes after the 29°C jump, so this case is **NOT_TESTED** for v2 and must not be backfilled into its forward cohort.
- `2026-08-18T06:51Z`: screenshots show 29°C near 99%, YES 28°C at zero after a displayed transient peak, and no surviving 30°C probability.

## What the system actually traded on paper

- Managed lifecycle position: YES 30°C, entry near 9¢, 11.111 shares, total paper cost about $1.0455.
- At `06:51Z`, executable exit evidence was about 0.4¢ and after-cost open mark was approximately `-$1.0033`.
- This is an open mark, not realized paper TP and not official settlement PnL.
- NO 29°C and YES 31°C broad receipts overlap the same station/date risk and must not be added to the managed YES 30°C line as independent profit evidence.

## Opportunity accounting

### YES 28°C transient

- **Displayed move:** roughly 30–45% for much of the chart, a late peak around 60%, then zero.
- **System awareness:** station 28°C was observed, but YES 28°C was absent from the paper receipts.
- **Entry/exit executability:** **NO_EVIDENCE**. The screenshot is not a timestamped book and no causal YES 28°C entry or exit receipt exists.
- **Conclusion:** an interesting transient, but not a proven missed executable TP.

### YES 29°C final market leader

- **Displayed move:** roughly the mid-20s/30s to 99% late in the market.
- **System awareness:** the operational 29°C jump was recorded.
- **Entry executability before repricing:** **NO_EVIDENCE** from the reviewed artifacts. By the `05:25:52Z` paper capture, NO 29°C was offered near 10¢, implying the market already strongly favored YES 29°C.
- **Conclusion:** the weather event was seen, but the correct YES basket was not selected in time.

### YES 30°C paper position

- **Entry executability:** **PROVEN** at about 9¢ in the retained paper book.
- **Outcome so far:** strongly negative open executable mark; settlement pending.
- **Conclusion:** this is a real selector error in paper accounting, not merely a chart illusion.

## Repeated pattern

This matches the earlier Manila 2026-08-13 and 2026-08-14 cases: the exact reached bucket later associated with the winner was omitted while neighboring/upper baskets received attention. In the narrow stored Manila reached-bucket review set for Aug 13, Aug 14, and Aug 18, exact winning YES capture is `0/3`.

It also matches Busan 2026-08-18: rapid warming was detected, but the system bought current-NO plus upper YES tails rather than the exact reached winner.

For the previously enumerated displayed-transient cohort plus this Manila case, displayed transients are now `6/6`; timestamped executable TP remains only `4/6`. Manila must not be promoted to executable evidence without a causal YES 28°C book and exit.

## Failure layer

- **Primary:** model/selector — exact reached/current YES was omitted in favor of an upper-tail continuation basket.
- **Secondary:** timing — the first retained book tied to the 29°C jump was already late for a cheap YES 29°C entry.
- **Execution:** healthy for the wrong YES 30°C basket; absent for the correct 28°C/29°C baskets.
- **Source integrity:** partial mismatch between the reviewed retained WU sequence and the operational 29°C state requires explicit provenance, not a relaxed settlement guard.
- **Lifecycle bridge:** healthy for the wrong 30°C position; therefore this is not chiefly an observation-to-position persistence failure.

## Learning and next honest test

Do not rewrite Cycle 6 or the active lag cohort from this resolved chart. Feed Manila into the existing frozen reached-vs-next investigation and compare, forward-only:

1. exact reached/current YES;
2. exactly next-degree YES;
3. upper-tail continuation YES;
4. current-bucket NO.

Require clean station authority, a causal pre-move book, minimum-order-valid $1 VWAP, and separate market/limit execution. Preserve TP25/50/90 only after a real paper entry. The repair hypothesis is that rapid-step markets need an explicit exact-reached receiver alongside — not replaced by — continuation logic.

