# Market anomaly scan — 2026-08-02

## Status

Preliminary, observation-only review. No 2 August v10 position had an official
token settlement at the time of this scan. Market movement is therefore not
reported as final profit or final weather truth.

The scan did not change the degree formula, live trading, Telegram, risk, or
orders.

## Evidence scanned

- Server 68 archive:
  `outputs/temperature_ladder_books/books_2026-08-02.jsonl`.
- 261,584 JSONL rows, zero parse errors.
- 144,243 rows aligned to market date 2026-08-02.
- 1,056 YES/NO tokens.
- Real bid/ask ladders and executable $1 fills were used. Chart percentages or
  last-trade prices were not used as execution evidence.
- Latest source/market consistency comparison covered 43 current events. A
  usable running station maximum was present for 25; 11 of those 25 had a
  leading market bucket different from the bucket implied by the running
  maximum.

## Strong weather/market transitions

### Milan / LIMC

This is the clearest repeated late-heating migration.

- The `31 or below` basket peaked near 64.6% around 12:40 local and fell near
  0.25% by 14:55.
- The 32°C basket later reached about 38%, but the station maximum advanced
  from 32°C to 33°C at about 16:35 local.
- The 33°C basket reached about 71.5% around 15:45, then fell near 0.25% by
  17:00 as the running maximum advanced again to 34°C around 17:20.
- By 17:35 local the 34°C basket led with a real bid near 91%.
- v10 opened current 32°C YES at 15:22 local, executable ask 9.6%, bid 1.7%,
  spread 7.9%. The frozen forward journal correctly retained that first
  position, but the degree became obsolete during continued late heating.

Preliminary classification: real weather reversal / wrong degree / retained
too early. Add to the permanent control set after official settlement.

### Karachi / OPKC

- 30°C YES was available near a $1 average ask of 0.7% around 09:00 local,
  before aligned source evidence was available.
- The station source first showed an inside-30°C running maximum around 15:20
  local. At that point the book still showed roughly bid 20.7%, ask 34.7%, with
  substantial depth.
- The same 30°C token later reached an executable bid near 99.8%.
- v10 opened +2 / 32°C YES around 15:41 local at a 3.98% average ask instead of
  current 30°C. The current 30°C entry available after weather confirmation
  was therefore missed.

Preliminary classification: real weather confirmation plus delayed market
repricing; wrong-degree paper selection. Add after official settlement.

## High-priority source/market disagreements

These are not yet classified as weather reversals. They require the official
final source and token settlement.

### Hong Kong / HKO

- HKO Regional Weather retained a running maximum of 28.9°C, which maps to the
  28°C basket under `one_decimal_floor`.
- 26°C YES nevertheless moved from an executable 20% ask at 13:20 local to an
  84% bid around 15:05, fell to a 19% bid around 15:55, and later reached a
  99.8% bid around 22:45.
- The weather maximum remained 28.9°C throughout this price reversal.
- HKO Daily Extract was still `final_not_published`; VHHH remained context-only.
- v10 selected 29°C YES at 0.1% around 18:41 local.

Preliminary classification: market reversal without a matching HKO weather
reversal; possible late calculation, date/token issue, or provisional/final
source disagreement. Do not infer a winning basket before Daily Extract and
token settlement.

### Shenzhen / ZGSZ

- 28°C YES peaked near 88.5% around 15:05 local and collapsed near 3% by 15:50.
- 29°C YES was available around 12% at 15:20 and had a real 52% bid around
  15:50 before collapsing.
- 30°C YES rose from a $1 average ask near 4.4% around 13:20 to a 77% bid around
  16:05 and later near 99.9%.
- The retained WU running maximum was still only 29°C while the market strongly
  preferred 30°C.
- v10 later opened 29°C YES at 0.1%, after the market had largely migrated to
  30°C.

Preliminary classification: real multi-basket market migration, but final
cause unresolved; likely source lag/revision or source/market disagreement.

### Qingdao / ZSQD

- 37°C YES rose from 25% ask around 12:35 local to a 79% bid around 13:00, then
  fell to about 0.1% by 17:35.
- The retained station maximum later reported 37°C, while the market made 36°C
  the near-100% leader.
- v10 opened 37°C YES near 0.1%; its +2 observation was missing, so the passport
  is partial.

Preliminary classification: direct source/market contradiction. Official WU
final and token settlement are required.

### Manila / RPLL

- 30°C YES moved from 13% ask around 13:50 local to an 88% bid around 14:10 and
  later near 99.9%.
- The retained WU running maximum was 29°C.
- v10 opened current 29°C YES near 0.1% while 30°C was already the dominant
  market basket.

Preliminary classification: source lag/revision or wrong source maximum; not a
confirmed weather reversal yet.

## Broader consistency radar

At the latest checked generation, leading-market versus running-maximum
mismatches were also present for:

- Chongqing: market 33°C versus source-implied 31°C;
- Singapore: market 32°C versus source-implied 33°C;
- Beijing: market 35°C versus source-implied 34°C;
- London: market 27°C versus source-implied 28°C;
- Amsterdam: market 26°C versus source-implied 27°C;
- Warsaw: market 24°C versus source-implied 26°C;
- Madrid: market 37°C versus source-implied 36°C.

Higher market baskets can be anticipation of additional heating. A market
basket below an already printed running maximum is physically impossible if
the source identity and rounding are correct, so those lower-basket mismatches
have priority for source/date/token verification.

## Model lessons

1. Milan proves that one late-afternoon maximum can invalidate several
   successive baskets. Time-to-peak and replacement economics must remain
   visible beside the frozen first-position result.
2. Karachi shows a genuine post-confirmation entry in the current basket that
   v10 did not select; this is a degree-choice error, not an absence of market
   opportunity.
3. HKO demonstrates why Regional Weather, Daily Extract, and VHHH must remain
   separate. Price alone cannot override the official HKO contract.
4. Shenzhen, Qingdao, Manila, and the broader radar show that a running WU
   maximum and the market can materially disagree. Preserve both; do not add a
   hard filter or silently substitute the market price for weather truth.
5. Very cheap asks with no bid can generate extreme model expected PnL. They
   remain valid observations, but require later executable bid and official
   settlement before being called profitable.

## Acceptance status

- Confirmed official v10 closes from 2 August at scan time: 0.
- All candidates remain observations until official source and token results.
- Recommended first deep replays after settlement: LIMC, OPKC, HKO, ZGSZ,
  ZSQD, and RPLL.
