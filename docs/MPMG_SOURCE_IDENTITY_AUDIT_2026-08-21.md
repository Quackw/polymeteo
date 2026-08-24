# MPMG Source Identity Audit & Repair — 2026-08-21

## MPMG ROOT CAUSE

`MPMG before: 0/45 usable`.

Это не ошибка `MPMG ↔ MPTO`, не UTC/local-date, не C/F и не округление.
Причина состоит из двух отдельных технических разрывов:

1. **36/45 — `MODEL_VALUES_NEVER_CAPTURED`.** В atomic event доказаны MPMG,
   `America/Panama`, reached transition, generation и exact-next book, но
   `source_missing=[model_values]`. Оба runtime-плана IFS/AIFS содержат 48
   станций и единственной активной request-станцией вне обоих планов является
   MPMG. В текущих и исторических model exports MPMG отсутствует.
2. **9/45 — `ZERO_STATION_DATE_EVENTS`.** Atomic generation содержит ноль
   подходящих station/date events (`targets=0`, `events=0`). Случаев с двумя
   или более совпадениями нет. Это не duplicate ambiguity.

Исторические model values и exact generation rows нельзя восстановить позже
без hindsight. Поэтому строгий validator правильно оставляет все 45 пакетов
отклонёнными.

## EVIDENCE

- Read-only archive: `/private/tmp/transition-v2-full-archive/captures`;
- воспроизводимый per-case audit:
  `/private/tmp/mpmg_source_identity_audit_v1.json`;
- archive coverage after repair:
  `/private/tmp/transition-v2-after-mpmg-audit.json`;
- runtime model plans:
  `/opt/weather-hunt/new-chat/inputs/models/ifs_shadow_plan.json` и
  `/opt/weather-hunt/new-chat/inputs/models/aifs_shadow_plan.json`;
- market/source identity contracts:
  `core/market_source_passports.py`, `work/wu_registry.py`,
  `work/aviation_weather_enrichment.py`.

Распределение 45 случаев: 36 missing model values, 9 zero events, 0 ambiguous
matches. Все request IDs уникальны; station/date/unit и observed/captured clock
согласованы. Там, где event существует, generation identity совпадает.

## REPAIR

Добавлен read-only guard `core/model_shadow_plan_coverage_v1.py`. Он требует
явного присутствия каждой required settlement station в каждом model plan и
возвращает `BROKEN` при выпадении MPMG. Alias/default/угадывание запрещены.

Добавлен воспроизводимый per-bundle классификатор
`work/audit_mpmg_source_identity_v1.py` и regression tests. Transition V2
validator не менялся. Runtime plans не изменялись и сервисы не перезапускались.

## BEFORE / AFTER

- `MPMG before: 0/45 usable`
- `MPMG after: 0/45 usable`

Ноль после ремонта — правильный причинный результат: repair выявляет и не даёт
повторить тихое выпадение станции, но не подделывает отсутствующую историю.

## ARCHIVE-WIDE IMPACT

- `atomic_event_source_incomplete`: 36, только MPMG;
- `exact_station_date_event_missing_or_duplicate`: MPMG 9, ZGGG 12.

Следовательно, отсутствие forecast model coverage специфично для MPMG, а
zero-target generation — системная сигнатура, встречающаяся также у ZGGG.
Validator не стал принимать ни один такой случай.

Полный повтор архива неизменен: 4043 bundles, 3671 frozen, 372 rejected,
0 unreadable. Контроли LTAC/SBGR не изменились; KLGA superseded cases не были
возвращены.

## TESTS

- targeted + Transition/control suite: `61 passed`;
- полный archive coverage: 4043/4043 прочитаны;
- future-label, causal sequence и superseded-before-book regression tests
  остались зелёными.

## SAFETY

Новых входов, bucket/sizing/TP/owner/replacement/PnL изменений нет. Runtime,
activation boundary, live orders, risk и Telegram не менялись. Server68
использован только read-only.

## VERDICT

`HISTORICAL_EVIDENCE_UNRECOVERABLE`

До обучения `P(next)` не переходить. Для будущего восстановления MPMG нужен
отдельный безопасный runtime этап: добавить MPMG одновременно в IFS/AIFS планы,
проверить plan-coverage guard и собрать новые forward generations. Он не может
сделать старые 45 случаев причинно пригодными.

## FORWARD SOURCE COVERAGE REPAIR — 2026-08-21

Следующий отдельный этап выполнен только для будущих shadow generations:

- backup обоих compute-планов:
  `/srv/weather-compute/backups/mpmg-forward-source-coverage-v1-20260821T0915Z`;
- MPMG добавлена ровно один раз в IFS и AIFS plans: Albrook `8.9733,
  -79.5556`, `America/Panama`; число станций `48 -> 49`;
- IFS canary `ifs-2026-08-21T090904+0000`: 4 MPMG rows, строка полного дня
  2026-08-21, `tmax_c=29.817`, local peak `10:00`;
- AIFS canary `aifs-2026-08-21T090950+0000`: 4 MPMG rows, строка полного дня
  2026-08-21, `tmax_c=30.67`, local peak `13:00`;
- штатный compute sync опубликовал обе generations на Server68 в 09:10 UTC,
  errors=0, `shadow_only=true`, `live_trading_allowed=false`.

Два вычислительных canary доказаны. Два естественных `reached` canary ещё не
могли произойти: в Panama раннее утро. Они должны возникнуть только из нового
фактического максимума MPMG; искусственно создавать их или приписывать им
сегодняшние forecast rows запрещено.

Исторический verdict остаётся `HISTORICAL_EVIDENCE_UNRECOVERABLE`. Forward
source coverage теперь технически восстановлено, но причинная end-to-end цепь
получит `PROVEN` только после двух естественных новых atomic bundles.
