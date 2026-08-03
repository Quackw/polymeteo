# 3 August causal repair replay

Status: code/source repair verified locally; historical replay complete where
the raw archive is sufficient; official settlement remains pending for the
four cases below. No future result was used to manufacture an early weather
probability.

## What the raw archive proves

| Case | Atomic book proof | Weather proof available at decision time | Honest verdict |
|---|---|---|---|
| Hong Kong / HKO | 158 generations; HKO/VHHH and all ladder books preserved | HKO official live/max present | wrong initial 25°C degree; only a loss-reducing 0.001 exit window, no profitable late switch proven |
| Lucknow / VILK | 31 bid 0.42 and 33 ask 0.08 in one generation | fresh METAR existed externally but passport was `row_missing` | technically executable replacement; causal model probability unavailable; official final pending |
| Beijing / ZBAA | 36 bid/ask 0.099/0.151 at 12:30 with real depth | model/weather probability was null and source date was stale | genuine market lead, but no honest claim that Polymeteo forecast 36°C; final source still required |
| Chongqing / ZUCK | 24 bid/ask 0.08/0.11 at 10:00 with real depth | fresh rain/OVC METAR existed externally but was absent from passport | missed observation in a cold-rain lock; no causal monetary entry can be credited retroactively |

All four same-time book sets have a shared `capture_generation_id` inside the
case. The old/current/next books, depth and spreads were not inferred from the
screenshots.

## Repairs now present in canonical code

1. HKO WeatherBuck paper snapshots load `hko_official_temperature_latest.json`
   directly. HKO=28.9°C with VHHH=30.5°C stays in the 28°C market bucket.
2. Missing, stale or wrong-date HKO snapshots are retained with explicit
   source status and cannot silently fall back to VHHH.
3. VHHH current/max remains visible as aviation context with
   `vhhh_decision_influence=false`.
4. Full and partial paper fills now record requested, filled and unfilled
   shares, cash, every level used and both fees. An incomplete exit does not
   execute a full replacement or disappear from the evidence.
5. The v11 degree-selection formula is unchanged. These changes repair source
   identity and accounting only.

## Runtime boundary still quarantined

The executor's generic `weather_day_state_full_shadow.json` still contains a
legacy HKO row whose `day_max=30.0` and embedded raw METAR comes from VHHH,
while the official HKO snapshot says running max 28.4°C. Correct paper
consumers already bypass this value, but the shared executor state must not be
modified casually because it may feed live/Telegram consumers. Until separate
authorization for that shared boundary, it is legacy context only and cannot
be evidence for HKO decisions or green source-contract health.

## Acceptance state

- HKO source separation in the repaired paper consumer: locally proven.
- Real bid/ask/depth/fees and partial-fill accounting: locally proven.
- Hong Kong and Lucknow replay: complete, with official outcome still pending.
- Beijing and Chongqing: market/weather failure replayed; final settlement
  attachment pending.
- General 18-case replay remains valid from the prior verified run and must be
  rerun after deployment of this isolated patch.
- v11 forward target remains 0/20 officially closed at the time of this note;
  no profitability claim is made.

## Server canary — accepted

- Mac/server-68 code hash:
  `032321fa8988972a872bbcf59414872b3916f17fb264741709f3c6bfe5ed4a26`.
- Two complete final-code cycles finished with `Result=success`, exit 0 and
  `NRestarts=0`; no OOM, traceback, error or failed unit was found.
- The first cycle compacted the legacy 60 MB runtime state. The following
  cycle used 339.6 MB peak instead of reaching the 500 MB cgroup boundary.
  Only the duplicate derived cache was reduced from four to two hours; the
  90-minute calculation window plus 30-minute margin and all raw journals
  remain available.
- Real server report: HKO current/running max 27.0/28.4°C; VHHH current/running
  max 28.0/30.4°C; `vhhh_decision_influence=false`.
- Executor sync is fresh, `shadow_only=true`, `live_trading_allowed=false`.
  v11 safety remains paper-only with live, Telegram, risk and orders unchanged.
