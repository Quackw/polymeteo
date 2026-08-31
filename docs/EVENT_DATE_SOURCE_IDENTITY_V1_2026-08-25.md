# Event-Date Source Identity V1 — proof report

Date: 2026-08-25

Activation boundary: `EVENT_DATE_SOURCE_IDENTITY_V1_20260825T191026Z`

Scope: source identity and observation health only; no trading-policy change.

## Cause

The runtime station registry contained historical source preferences, while
new Polymarket events can declare a different resolution source. In
particular, several NOAA-settled events still had WU in the static registry.
The ladder received the event rules, but the downstream source-authority
audit ignored them and could treat the WU diagnostic maximum as authoritative.

## Repair

- Discover all temperature events from the live Polymarket temperature pages.
- Build an immutable contract for exact `station + local_date + event_slug`.
- Require exact identity, unit, provider and contract hash in the ladder.
- Fail closed when the exact contract is missing or any key differs; no
  nearest-event, neighboring-date or provider fallback exists.
- For NOAA events, use the event-bound NOAA/METAR running maximum and retain WU
  only as diagnostic evidence. WU can authorize only a WU-declared event.
- Discover unconfigured markets for source coverage without silently enabling
  them for paper trading.

## Live evidence

- August 26 page: 51 discovered markets, 51/51 exact contracts covered.
- Provider split: 48 `NOAA_WRH`, 2 `WU` (Taipei/RCSS and Jinan/ZSJN), 1 `HKO`.
- Jinan/ZSJN and Zhengzhou/ZHCC are visible in source coverage but remain
  `strategy_runtime_station_configured=false`, `paper_entry_allowed=false`.
- Three-date runtime publication: 149/149 exact identity matches; 0 mismatch,
  0 unproven.
- First post-boundary ladder: 79 events, 1738 rows; exact event contract
  79/79; provider split 77 NOAA, 1 WU, 1 HKO; NOAA events using WU as the
  reference source: 0.
- First source-authority audit after repair: 49 current events GREEN, 30 future
  events FUTURE_PENDING, BROKEN 0, source conflicts 0. KAUS, KDAL and ZGSZ are
  GREEN with `noaa_event_contract_running_max`; RCSS initially became GREEN
  with WU. A later natural cycle had 48 GREEN and RCSS `NO_EVIDENCE` while its
  WU history confirmation was pending. That is the intended fail-closed state,
  not provider substitution.
- Runtime code identity: 269/269 PROVEN. Canonical active entrypoints: 126/126
  matched. Shared write targets: 0. Failed systemd units after health refresh: 0.

`NO_EVIDENCE` at the aggregate source-authority level is caused by the 30
future-dated events. It is not a RED source conflict; all current events are
GREEN.

## Safety and persistence

- Backup: `/opt/weather-hunt/backups/event-date-source-identity-v1-20260825T191026Z`.
- Hash manifests register all changed active files and the installed systemd
  drop-in. Git source, Server68 runtime and installed drop-in hashes are closed.
- Existing paper history was not rewritten. After the repair the transition
  state still has 2 active positions. Safety evidence reports paper/shadow
  only, with live, orders, risk and Telegram unchanged/off.
- Jinan and Zhengzhou require a separate onboarding decision; source discovery
  alone cannot create an owner or position.

## Test evidence

- Focused source/contract/ladder/authority suite: 118 passed.
- Negative coverage includes wrong event/date identity, non-exact contract,
  provider mismatch and the prohibition on WU authority for NOAA events.
- Full suite: 6210 passed, 29 skipped, 180 subtests passed.
