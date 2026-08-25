# WU Fast Event Source Authority v1 — 2026-08-25

## Итог

Устранён системный дефект: совпадение ICAO больше не позволяет WU fast
авторизовать causal reached для события, которое рассчитывается по NOAA/HKO
или имеет недоказанный exact event contract.

Forward boundary:
`WU_FAST_EVENT_SOURCE_AUTHORITY_V1_20260825T141150Z`.

Старые requests, карточки, позиции и PnL не переписывались.

## Причина

`work/capture_wu_fast_current.py` раньше требовал identity только для двух
локальных специальных случаев. Остальные станции получали
`legacy_station_location_identity / NOT_REQUIRED`. Поэтому одинаковый ICAO
мог скрыть различие провайдера.

На OEJN 25 августа WU показал reached `37°C`, а NOAA-контекст retained high
water оставался `36°C`. Текущие правила события используют NOAA, но WU reached
успел обусловить Transition V2.

## Ремонт

- Добавлен отдельный producer exact Polymarket event contracts за `D-1/D/D+1`.
- Producer сохраняет provider, station, date, event URL, contract hash и
  identity status в отдельный runtime artifact.
- WU fast принимает causal reached только когда exact event contract доказывает
  `provider=WU`, ту же station/date и exact event URL.
- NOAA/HKO, другой день, другой URL, отсутствующий, неоднозначный или
  неготовый контракт дают fail-closed status. Raw WU observation сохраняется.
- Request теперь несёт event contract status/hash/provider.
- Добавлены отдельные systemd service/timer и drop-in основного WU observer.

## Server68 proof

- Backup:
  `/opt/weather-hunt/backups/server68-event-source-authority-v1-20260825T140729Z`.
- Producer: active hourly timer, natural run success.
- WU observer: active minute timer, drop-in installed.
- Runtime identity: `PROVEN 261/261`.
- Server audit: `147` event rows (`D-1/D/D+1`), event missing `0`.
- 25 August: `47/49` event families are NOAA, `1` HKO, `1` WU.
- Positive control RCSS: exact WU contract `PROVEN`.
- Negative control OEJN: `SOURCE_IDENTITY_CONFLICT`, reason
  `operational_wu_vs_settlement_noaa_wrh`.
- First natural post-boundary WU cycle: `8/8` observations retained, causal
  requests `0`; all eight selected markets were exact NOAA conflicts.
- Post-boundary requests with bad identity: `0`.
- Live/orders/risk/Telegram mutations: `0`.

## Tests

- Targeted source identity and systemd tests: green.
- Final full suite: `6179 passed`, `29 skipped`, `180 subtests`, failures `0`.
- Runtime identity closure after deployment: `PROVEN 261/261`.

## Не изменено

FULL/SIMPLIFIED, probabilities, features, bucket choice, thresholds, sizing,
TP, economic owner, existing positions, historical PnL and official
settlements.

## Forward acceptance

Implementation/runtime negative and positive controls are proven. Natural
station-day acceptance remains `0/2`: count only new post-boundary events where
an exact WU event contract produces a request, and a NOAA event under WU
observation is suppressed. Historical OEJN is diagnostic only.
