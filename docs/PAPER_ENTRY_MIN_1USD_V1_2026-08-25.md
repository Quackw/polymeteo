# Paper Entry Minimum $1 V1 — 25 августа 2026

## Результат

Boundary: `PAPER_ENTRY_MIN_1USD_V1_20260825T182959Z`
(`2026-08-25T18:29:59Z`).

Новый paper-entry Transition V2 теперь проходит единый причинный sizing:

`gross book cost >= $1 AND shares >= order_min_size`.

Расчёт идёт по сохранённым ask-levels с частичным использованием последнего
уровня и реальным VWAP. Правило `$1 OR 6 shares` больше не имеет права создать
позицию. Недостаточная полная глубина возвращает
`INSUFFICIENT_DEPTH_FOR_MIN_1USD`; отсутствие причинной ask-лестницы также
закрывается отказом. `best_ask` не используется как синтетическая глубина.

Защита применена в трёх точках:

1. Canary card формирует новый immutable execution receipt из causal ladder.
2. Natural Paper Bridge повторно проверяет gross `$1`, venue minimum и новый
   contract marker перед owner/position mutation.
3. FAST/CONTROL Operational Edge использует тот же sizing независимо для
   каждого своего причинного стакана.

Изолированный Canary 2 также переведён на тот же helper. Погодная модель,
FULL/SIMPLIFIED, exact-next, threshold/value, fee formula, TP, owner semantics,
live/orders/risk/Telegram не менялись.

## До → после

- До: `5 shares @ 6¢ = $0.30` могло пройти через альтернативу `shares >= 6`
  после старой нормализации.
- После: вся доступная ladder стоимостью `$0.30` получает
  `INSUFFICIENT_DEPTH_FOR_MIN_1USD`.
- После: если несколько ask-levels дают `$1`, берётся минимальное дробное число
  shares, а receipt сохраняет каждый использованный уровень.
- Если `order_min_size` дороже `$1`, выполняется именно venue minimum.

## Исторический аудит

Read-only аудит state Server68 перед boundary:

- paper positions: `46`;
- gross entry cost ниже `$1`: `0`;
- старые позиции переписаны: `0`;
- исторический PnL изменён: `0`.

Первый post-deploy bridge cycle:

- positions/owners до: `46/46`;
- positions/owners после: `46/46`;
- state SHA256 до/после одинаков:
  `c6cf74cf71095474b24a44d8bdce7f917bb37b6a508b8b84f96214ef91546329`;
- новых entries: `0`;
- `new_gross_below_1usd_count=0`;
- `entry_minimum_audit.status=PROVEN`;
- live order mutations: `0`.

Натурального нового paper-entry после boundary пока не было. Поэтому
forward-гарантия доказана кодом, тестами и fail-closed bridge, а первая
естественная позиция остаётся ожидаемым дополнительным наблюдением.

## Москва YES17 — read-only replay

Ключ: `UUWW / 2026-08-25 / reached16 → YES17`.

- token:
  `840410359899191670339775989280257029986013725475706922194060370849295890360`;
- captured: `2026-08-25T11:30:57.981291Z`;
- book hash: `e330a7c0e019cfba1a2eabf387ee33014adca05b`;
- order minimum: `5`;
- использовано: `10 @ 6¢` и `5.7142857143 @ 7¢`;
- shares: `15.7142857143`;
- VWAP: `6.36363636¢`;
- gross: `$1.00000000`;
- fee: `$0.04682000`;
- total: `$1.04682000`.

Москва не получает depth-block: полный причинный стакан позволял исполнить
`$1`. Replay не создаёт историческую позицию и не меняет PnL.

## Проверки и установка

- профильные tests: `112 passed`;
- full suite: `6196 passed`, `29 skipped`, `180` subtests, failures `0`;
- runtime identity: `267/267`, `PROVEN`;
- topology identities: `126 matched`, hash mismatch `0`, unregistered `0`,
  shared writers `0`;
- общий topology остаётся `BROKEN` из-за ранее существовавшего failed
  `weather-architecture-repair-shadow-v1.service`, не из-за этого ремонта;
- backup:
  `/opt/weather-hunt/backups/paper-entry-min-1usd-v1-20260825T182959Z`.

## Статус

`IMPLEMENTED_AND_DEPLOYED — FORWARD_NATURAL_ENTRY_PENDING`.
