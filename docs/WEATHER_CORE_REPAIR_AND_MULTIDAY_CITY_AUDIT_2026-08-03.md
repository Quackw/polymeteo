# Weather core repair and multiday city audit — 2026-08-03

## Scope and safety

This repair is shadow-only. It does not change live trading, Telegram, risk,
orders, or the frozen v11 money decision. All market and weather observations
remain retained.

## Confirmed weather-core defects

### Seasonal thermal lag

The legacy dynamic peak formula produced a base lag of about 0.8 hours near
northern summer solstice and 2.0 hours near northern winter solstice, despite
the intended physics and code comments specifying the opposite. The same
calendar phase was also used in both hemispheres.

The shadow repair now:

- centres northern summer near day 172 and southern summer near day 355;
- increases the solar-noon-to-Tmax prior from winter to local summer;
- records hemisphere, seasonal factor, base lag, latitude factor, method and
  `decision_influence=false`;
- keeps measured station-specific peak profiles primary and the physical lag
  as a fallback/advisory prior.

### Bucket probability surface

The old shadow bridge calculated a limited integer window and renormalised the
visible buckets. It also used the generic ±0.5°C interval for every city.

The repaired shadow surface now:

- expands adaptively to at least six standard deviations;
- retains explicit lower and upper tail probability;
- does not hide excluded mass through local renormalisation;
- supports station-specific bucket rules;
- maps HKO 28.0–28.9°C to 28°C with `one_decimal_floor`;
- remains `decision_influence=false` until causal replay and forward evidence.

## Multiday city-market history

Available atomic ladder archives currently cover 1, 2 and 3 August 2026. The
first pass exposed a measurement defect: ask-only or bid-only books could be
treated as a comparable price and create a false leader switch. The repaired
profile uses a two-sided bid/ask midpoint for movement classification and
retains one-sided quotes separately as liquidity observations.

Cleaned daily coverage:

| Date | High reversal | Frequent leader flip | Directional repricing | Mixed | Quiet | Insufficient |
|---|---:|---:|---:|---:|---:|---:|
| 2026-08-01 | 24 | 8 | 5 | 0 | 0 | 11 |
| 2026-08-02 | 32 | 11 | 3 | 1 | 0 | 1 |
| 2026-08-03 | 19 | 5 | 5 | 10 | 8 | 1 |

Three sufficiently sampled days are required before assigning a repeated
character. This is still a short three-day market sample, not a permanent city
climatology.

### Repeated reversal/leader-flip behaviour in the available sample

`CYYZ EDDM EFHK EGLC EHAM EPWA FACT HKO KAUS KBKF KLAX KLGA KMIA KORD KSEA
LEMD LFPB LIMC LLBG LTAC LTFM OEJN OPKC SAEZ SBGR UUWW VILK ZBAA ZGSZ ZHHH
ZSQD ZUUU`

### Mixed three-day behaviour

`KATL KDAL KHOU KSFO MMMX`

### Insufficient clean three-day coverage

`NZWN RCSS RJTT RKPK RKSI RPLL WMKK WSSS ZGGG ZSPD ZUCK`

No city qualifies as permanently quiet or permanently directional from only
these three dates. The eight quiet observations on 3 August must not overwrite
the stronger movement seen on 1–2 August.

## Verification

- Focused weather, probability and movement tests: passed.
- Full local suite: `4558 passed, 21 skipped, 10 warnings, 178 subtests passed`.
- Direct launch of the peak RCA script from `/tmp`: passed.
- Historical book analysis was executed read-only beside the 7 GB server
  archive; no runtime service was restarted.
- Server-68 canary initially exposed a false-green packaging gap: the offline
  probability script was present without `forecast.normal_bucket_probabilities`
  and `project_paths`. The canonical unchanged dependencies were installed and
  imports/compilation then passed. This script has no production snapshot feed
  on server 68, so integrated probability generation remains explicitly
  unproven rather than silently green.
- Two server-side pure shadow cycles returned HKO best bucket 28, total
  probability mass 1.0 and `decision_influence=false`.
- At 14:39 UTC server 68 had a three-minute-old 48-city ladder snapshot with
  zero capture errors and protected flags unchanged. `weather-hunt.service`
  was active; no failed units were reported.
- Server 174 executor, paper outcome observer and strict-window observer were
  active; no code was deployed there.

## Remaining evidence boundary

The repair makes the weather and probability shadow layers internally
consistent, but it does not prove profitability. Promotion into v11 requires a
causal replay with knowledge cutoffs and then at least 20 new officially closed
cases across at least three independent dates. Current v11 forward evidence is
still below that acceptance boundary.

## Atomic probability integration repair

The previously missing integration feed is now implemented as a separate
shadow passport producer. It reads one completed
`temperature_ladder_books/latest.json` generation and writes an atomic latest
passport plus one immutable archive file per `capture_generation_id`.

The adapter deliberately uses the market's captured Celsius intervals rather
than assuming a universal integer grid. This preserves 2°F US buckets, open
tail buckets and the HKO one-decimal floor rule in one probability surface.

Each event passport contains:

- source generation, source builder hash, probability builder hash and formula
  version;
- official weather role, current/running/final values and aviation context;
- calibrated IFS/AIFS/Herbie distribution over every listed market interval;
- current YES, current NO, next hotter YES and second hotter YES books with
  bid, ask, depth, spread and execution-cost observation;
- explicit `source_missing` and `market_bucket_not_listed` states without
  dropping the event;
- hard-coded paper-only safety and `decision_influence=false`.

The real 14 MB server snapshot produced 79 event passports. Forty-seven were
complete for their applicable local day; 32 future-day events were retained as
`source_missing` because current-day observed weather must not be presented as
future-day fact. A bounded two-minute systemd shadow timer is included for
automatic operation.
