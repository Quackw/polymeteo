# Settlement Source Identity v1 — local proof

## Простой итог

Добавлен локальный fail-closed контракт, который не позволяет живому METAR,
Open-Meteo, WU current или backend proxy автоматически становиться официальным
источником settlement. Контракт привязан к конкретному Polymarket event и его
точному `resolutionSource`.

Торговля и runtime не менялись. Ремонт пока существует только в worktree.

## Что найдено

1. Старый source passport мог считать глобальный station config достаточным,
   хотя exact event URL и объявленное название станции не были сохранены.
2. `HONG` — не настоящий station alias. Он мог появляться, когда общий parser
   принимал первое четырёхбуквенное слово из `HONG KONG` за ICAO.
3. Наличие котировок/live weather использовалось как признак операционной
   готовности, но не было отделено от готовности settlement identity.
4. В текущей topology уже 49 market configs. Запрошенный frozen fixture
   содержит 47; дополнительно присутствуют `KAUS` и `KDAL`. Они явно отмечены
   как находящиеся вне frozen-47, а не потеряны молча.

## Что изменено

- Новый event-specific contract сохраняет event slug/id/date, exact URL,
  declared station code/name, table/field, precision, finalization rule,
  fetch time и contract hash.
- Готовность разделена на:
  `operational_ready`, `settlement_identity_ready`,
  `settlement_finalization_ready`, `decision_ready`.
- `decision_ready` невозможен без валидного event-specific contract.
- Добавлены точные fail-closed reasons из ТЗ.
- Settlement source audit теперь сохраняет contract identity и hash рядом со
  старой диагностикой.
- Source passport backfill оставляет старый `HONG` видимым, но ставит
  `LEGACY_HONG_REQUIRES_EVENT_CONTRACT_MIGRATION`; silent alias запрещён.

## Before / After

| Market | До | После |
|---|---|---|
| Shenzhen / ZGSZ | WU/ZGSZ был глобальным паспортом; `45035 / Lau Fau Shan` хранился рядом без обязательного page-parity proof | Settlement строго `ZGSZ / Shenzhen Bao'an`; exact Shenzhen URL; `Daily Observations`; proxy только backend identity и требует timestamp/temp/max parity + fresh receipt + proof hash |
| Hong Kong / HKO | Основной паспорт HKO был правильным, но старый parser/artifact мог дать `HONG` | Только HKO принимается; `HONG` rejected с migration status; VHHH только operational context |
| FACT | Живой WU/config мог выглядеть достаточным | Exact event 22 Aug names `Cape Town International Airport Station` and URL station `FACT`; now `MATCH` locally |
| ZSQD | Живой WU/config мог выглядеть достаточным | Exact event 22 Aug names `Qingdao Jiaodong International Airport Station` and URL station `ZSQD`; now `MATCH` locally |
| Paris | Глобальный LFPB hardcode | Exact 22 Aug event names `Paris-Le Bourget Airport Station` and URL station `LFPB`; now `MATCH` locally. LFPG remains a separate per-event route and is never substituted |
| Karachi / OPKC | OPKC URL мог дать обычный contract | Masroor rule + OPKC/Jinnah URL = `OFFICIAL_SOURCE_CONTRADICTION`, fail-closed |

## Frozen 47-market table

- `MATCH` (10): CYYZ, FACT, HKO, LFPB, RKSI, SAEZ, SBGR, WMKK, ZGSZ,
  ZSQD.
- `MISMATCH` (1): OPKC.
- `UNPROVEN` (36): EDDM, EFHK, EGLC, EHAM, EPWA, KATL, KBKF, KHOU,
  KLAX, KLGA, KMIA, KORD, KSEA, KSFO, LEMD, LIMC, LLBG, LTAC, LTFM,
  MMMX, MPMG, NZWN, OEJN, RCSS, RJTT, RKPK, RPLL, UUWW, VILK, WSSS,
  ZBAA, ZGGG, ZHHH, ZSPD, ZUCK, ZUUU.

`UNPROVEN` не означает доказанную ошибку станции. Это означает отсутствие в
локальном evidence package полного exact event contract. Эти строки нельзя
объявлять готовыми через самоссылку на config.

Полная таблица: `outputs/settlement_source_identity_v1/latest.md`.

## Tests

- Current targeted settlement slice: `15 passed`; it includes exact FACT,
  ZSQD and Paris/LFPB event identity, Paris LFPG/LFPB non-cross-use, OPKC
  contradiction and frozen-47 coverage.
- Финальный полный suite текущего дерева:
  `6021 passed, 29 skipped, 180 subtests`.
- Проверены Shenzhen proxy parity, METAR-vs-final precedence, HONG/HKO/VHHH,
  FACT/ZSQD readiness, Paris switch, Karachi contradiction, URL drift и все 47
  frozen rows.

## Safety

- Deployment: `0`.
- Runtime restart: `0`.
- Activation boundary: не создавалась.
- Model/probabilities/bucket/threshold/sizing/TP/owner/positions/PnL: без
  изменений.
- Live/risk/orders/Telegram: не включались и не менялись.

## Verdict

`PARTIAL`: локальный contract/router и fail-closed tests доказаны. 36 строк
остаются честно `UNPROVEN`; их event contracts нужно заполнять только из
сохранённого exact `resolutionSource`, а не из глобального station config.
