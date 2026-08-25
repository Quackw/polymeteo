# Transition V2 exact-token paper lifecycle v1

## Простой итог

Для уже существующих Transition V2 paper-позиций включено автоматическое
сопровождение их точного токена. Контур не выбирает новую корзину и не ищет
«похожий» рынок: он запрашивает только token позиции, проверяет asset id,
время, hash, minimum order, tick и полную bid-глубину на все shares.

При доказанном исполнимом результате не ниже замороженного TP25 публикуется
paper TP. Если TP ещё нет, сохраняется исполнимый open mark. Отсутствующая
глубина остаётся `NEEDS_EVIDENCE` и не превращается в фиктивный выход.

## Граница и контракт

- Contract: `TRANSITION_V2_NATURAL_PAPER_LIFECYCLE_V1_20260825T000700Z`.
- Activation boundary: `2026-08-25T00:07:00Z`.
- Policy: `FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1`.
- Book policy: `FETCH_CURRENT_EXACT_POSITION_TOKEN_ONLY_NO_FALLBACK`.
- Fee rate: `0.05`; TP return after all recorded costs: `0.25`.

## Что исправлено

1. Добавлен exact-token evaluator с полной исполнимой bid-глубиной.
2. Добавлен bounded observer с двухминутным timer.
3. Open mark и realized paper TP записываются раздельно; official settlement
   не подменяется ими.
4. Во время первой runtime-проверки найден shared-writer риск: observer и
   bridge могли писать один state. Контур переведён на single-writer:
   observer только публикует immutable lifecycle events, а единственный bridge
   применяет их к paper state.
5. Topology после ремонта показывает shared write targets `0`.

## Runtime evidence

Первый post-boundary runtime cycle проверил 23 позиции:

- owners/positions: `23/23` до и после;
- `5` позиций получили доказанный `CLOSED_TP`;
- realized paper TP: `+$27.86122530` суммарно;
- `5` позиций имели исполнимый open mark; snapshot open mark:
  `-$3.29518199`;
- official settlements: `0`;
- `13` позиций не получили фиктивный mark из-за недостаточной полной
  bid-глубины;
- entry mutations `0`, owner mutations `0`, live order mutations `0`.

После single-writer repair естественный observer cycle опубликовал `4`
exact-token mark events с paper state mutations `0`; следующий bridge cycle
применил ровно эти `4` события. Owner/position counts остались `23/23`.

## Dale Proof

### PROVEN

- exact token и asset id совпадают с позицией;
- более поздний/соседний token fallback отсутствует;
- TP считается по полной доступной bid-глубине и после exit fee;
- observer сам не меняет paper state;
- bridge является единственным state writer;
- runtime code identity `236/236 PROVEN`;
- timers active, failed units `0`, shared write targets `0`;
- full suite `6132 passed`, `29 skipped`, `180 subtests`, failures `0`;
- live/orders/risk/Telegram не включались.

### PARTIAL

- official closeout поддерживается state machine, но отдельный официальный
  producer этим ремонтом не подключался.

### NO_EVIDENCE

- пять realized paper TP не доказывают общую прибыльность стратегии: нужны
  независимые закрытые station-day, проигрыши и официальные результаты.

### CONTRADICTED

- нет.

## Backup / rollback

- Initial lifecycle backup:
  `/opt/weather-hunt/backups/transition-v2-natural-paper-lifecycle-v1-20260825T000700Z`.
- Single-writer repair backup:
  `/opt/weather-hunt/backups/transition-v2-natural-paper-lifecycle-single-writer-v1-20260825T0018Z`.
- Rollback: остановить только два lifecycle/bridge timers, восстановить четыре
  узко сохранённых файла и `state.before.json`, выполнить daemon-reload и
  вернуть timers. Другие торговые службы не затрагиваются.

## Значение для торговли

- Количество входов: не изменено.
- Выбор корзины: не изменён.
- Размер позиции: не изменён.
- TP: формула не изменена; теперь существующие позиции действительно
  сопровождаются по точному токену.
- Прибыль: впервые есть автоматические realized paper TP, но они не смешаны с
  open mark и official settlement и пока не являются доказательством общей
  прибыльности.
