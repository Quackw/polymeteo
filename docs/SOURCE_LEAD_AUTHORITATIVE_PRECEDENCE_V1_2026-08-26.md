# Source Lead authoritative precedence V1

Date: 2026-08-26

Boundary: `SOURCE_LEAD_AUTHORITATIVE_PRECEDENCE_V1_20260826T050036Z`

Scope: `source_lead_shadow_v1` only.  Transition V2 and all main paper
economics are unchanged.

## Cause

The source-divergence observer and atomic authoritative passport refresh on
different clocks.  A divergence event could therefore open from an older
authoritative maximum even though the exact atomic causal card had already
recorded the FAST value.  The downstream layer safely refused to create a
signal, but mislabeled the case as
`CAUSAL_FULL_CARD_FOR_OFFICIAL_REACHED_MISSING`.

VILK on 2026-08-26 is the natural diagnostic case:

- divergence authoritative value at open: `28°C`;
- FAST/WU value: `29°C`, first seen `04:22:59Z`;
- exact NOAA causal card: official `29°C`, target `30°C`;
- authoritative decision/record clock: `04:21:25Z`;
- exact target token agrees with the divergence FAST+1 book.

NOAA therefore preceded FAST by 94 seconds.  The apparent 20-minute FAST lead
was stale-view latency, not information edge.

## Repair

Before classifying a missing causal card, Source Lead now searches only for an
exact authoritative precedence proof.  It requires:

- same station and local date;
- same event slug and authoritative provider;
- authoritative reached greater than or equal to the FAST value;
- target exactly FAST+1;
- exact token equal to the immutable FAST_OPEN FAST+1 token;
- decision and record clocks no later than `fast_first_seen_at_utc`.

An exact match produces
`AUTHORITATIVE_REACHED_FAST_VALUE_BEFORE_FAST`, observation only, signal none,
trading mutations zero.  A later card, another event or another token cannot
invalidate FAST.

Old receipts and results are not rewritten.  Only natural post-boundary cases
use the new classification.

## Market/source census

The Polymarket weather page and Server68 registry both contain 49 markets for
2026-08-27.  Exact contract split is 47 NOAA_WRH, one WU (Taipei/RCSS) and one
HKO (Hong Kong); all 49 are identity `MATCH`.  The D-1/D/D+1 registry contains
147 rows, 147 matches, no missing or unproven identity.

The 44 static WU-to-NOAA drift warnings on Aug 27 are preserved evidence that
the event contract overrode the historical configured preference.  They are
not used as the authoritative source and are not silently erased.

## Verification

- focused source-lead/runtime closure: `22 passed`;
- full suite: `6225 passed`, `29 skipped`, `180` subtests;
- Server68 failed units: `0`;
- Server68 disk `71%`, available RAM about `2981 MB`, swap used `212 MB`;
- Server174 failed units: `0`, executor active, disk `79%`, available RAM about
  `2549 MB`, swap used `146 MB`.

Main formula, probabilities, reached, exact-next, sizing, TP, owners,
positions, PnL, live, orders, risk and Telegram are unchanged.
