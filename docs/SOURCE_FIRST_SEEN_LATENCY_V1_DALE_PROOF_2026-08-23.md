# Source First-Seen Latency V1 — Dale Proof — 2026-08-23

## Простой итог

Старое число около 25 секунд измеряло только внутреннюю часть цепочки
`Transition evaluation -> готовый аналитический результат`. Оно не доказывало,
когда Polymeteo впервые получил погодное наблюдение. Канонический clock первого
получения теперь записывается владельцем источника на Server174 и без подмены
доходит до ladder/high-water на Server68.

Ремонт observation-only. Он не меняет прогноз, корзину, вероятность, вход,
размер, TP, owner, cohort или PnL.

## Найдено

1. `last_good_metar_at` был временем последнего успешного опроса, а не первого
   появления конкретного METAR.
2. Server68 не владеет canonical day-state: его локальная копия каждую минуту
   заменяется поколением Server174.
3. Health-guarded `weather_day_state_full_shadow.json` правильно не продвигал
   деградированный snapshot как свежий, но вместе с этим скрывал уже доказанный
   first-seen clock от ladder.
4. Существующий high-water с тем же максимумом сохранял старую пустую ссылку и
   не мог дополниться clock того же самого наблюдения.

## Исправлено

- Добавлен стабильный hash одного source observation и ограниченная карта
  последних 32 identities. Повторный опрос и переход провайдеров `A -> B -> A`
  не сдвигают исходный clock.
- Server174 сохраняет и восстанавливает observation id, first-seen timestamp,
  status и bounded identity map в canonical `day_state.json`.
- Server68 ladder читает из canonical executor state только четыре first-seen
  поля. Полный погодный snapshot остаётся из health-guarded shadow. Overlay
  разрешён только при точном совпадении station/date и `status=PROVEN`.
- Пустой clock существующего high-water дополняется только когда совпадает
  точный observation timestamp. Более поздняя запись той же температуры не
  принимается.
- Transition latency receipt теперь разделяет source observation, first seen,
  weather snapshot, bridge и edge clocks. Legacy rows остаются читаемыми.

## Доказательство

- Server174 runtime backup:
  `/opt/polymeteo_executor/backups/source-first-seen-clock-v1-20260823T081403Z`.
- Server68 ladder backup:
  `/opt/weather-hunt/backups/source-first-seen-overlay-v2-20260823T082330Z`.
- Technical boundary:
  `SOURCE_FIRST_SEEN_LATENCY_V1_CANONICAL_20260823T082330Z`.
- Server174 runtime SHA-256:
  `a89f169908eac434e72570578169bd9bb8bb60d735eaed9898afefd785925912`.
- First-seen helper SHA-256:
  `eb7fb157439f4a831ee36c170fb32974d78bc5d11751b47451a568c204707cd3`.
- После первого canonical цикла Server174 имел `26` station rows со статусом
  `PROVEN`.
- Generation `executor-state-2026-08-23T081508Z` передал UUWW на Server68 без
  изменения identity/clock.
- Ladder generation `cbeb8ba4-e4ef-4ebf-967c-4690797c79b6` сохранил:
  - observation `2026-08-23T08:00:00Z`;
  - first seen `2026-08-23T08:14:06Z`;
  - тот же observation id;
  - `high_water_first_seen_status=PROVEN`.
- Bridge прочитал то же generation и честно оставил `OBSERVATION_ONLY`, потому
  что максимум не вырос. Новая сделка не создавалась.

## Тесты

- Focused first-seen/ladder/bridge/latency: `86 passed`.
- Полный suite: `6070 passed, 29 skipped, 180 subtests passed`; один existing
  runtime-manifest closure test остаётся красным из-за большого уже
  незакрытого пакета hash drift. Validator не ослаблялся и manifest не
  переписывался ради зелёного результата.

## Dale Proof

### PROVEN

- Clock создаётся canonical source owner, а не downstream consumer.
- Server174 -> published generation -> Server68 -> ladder/high-water identity
  проходит без fallback и без подмены поздним clock.
- Health guard не ослаблен.
- Trading mutations = 0.

### PARTIAL

- Installation canary доказал доставку одного уже существующего UUWW
  observation. Он не доказывает цель `<=5 минут`, потому что observation
  `08:00Z` существовал до server activation `08:14Z`.

### NO_EVIDENCE / UNPROVEN

- Forward reached acceptance остаётся `0/2`. Нужны два новых независимых
  station-day reached transitions после boundary.
- Фактическая end-to-end latency нового source observation до causal book и
  Transition edge ещё не доказана.

### CONTRADICTED

- Утверждение «всё решение приходит за 25 секунд» опровергнуто. Около 25 секунд
  относится только к внутреннему downstream участку, а не ко всей цепочке.

## Rollback

1. Server174: восстановить runtime и state только из указанного backup,
   перезапустить лишь `polymeteo-executor.service` в safe collector mode.
2. Server68: восстановить ladder file из overlay-v2 backup. State/journals не
   откатывать поверх новых естественных данных без отдельного обоснования.

## Следующий gate

Ничего больше не менять. Дождаться двух новых естественных reached transitions
после boundary и для каждого доказать:

`source observation -> first seen -> weather snapshot -> bridge -> causal book -> Transition edge`

с общей latency `<=5 минут`. До этого Stage B/direct path не активировать.
