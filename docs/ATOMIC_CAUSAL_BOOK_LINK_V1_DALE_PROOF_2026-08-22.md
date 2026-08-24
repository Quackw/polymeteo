# Atomic Causal Book Link v1 — Dale Proof

## Простой итог

Причинный стакан больше не ищется повторно после atomic capture. Transition V2
получает только тот стакан, который уже был сохранён для точного сочетания
`station + local_date + generation + token`. Если точного совпадения нет,
исполняемое преимущество не рассчитывается, а причина остаётся видимой.

Это улучшает честность доказательства входа и возможной прибыли, но не создаёт
новых paper-позиций и не меняет прогноз, корзину, размер, TP или владельца.

## Что было сломано

- Atomic probability passport уже сохранял причинный стакан в
  `higher_step_1_yes` и `market_ladder`.
- Edge projection читала отдельный более поздний market journal и не вызывала
  atomic market adapter.
- Старый downstream generation сравнивался с `shadow_observation_id`, а не с
  generation atomic capture.
- Поэтому существующий стакан мог выглядеть как `causal book missing`; отдельно
  существовал риск подстановки более позднего измерения.

## Что изменено

- Добавлен строгий atomic adapter без fallback.
- Обязательная identity: `station`, `local_date`, `generation`, `token`.
- Протянута lineage:
  `reached_event_id → atomic_capture_id → book_hash → transition_evaluation_id`.
- Downstream получает bid/ask ladders, depth, min order size, tick size, token,
  snapshot timestamp, book hash и возраст стакана при оценке.
- Причины отказа разделены на physical missing, token mismatch, generation
  mismatch, station/date mismatch, too late и lost link.
- Runtime projection сначала пытается прочитать точный source bundle atomic
  receipt. Более поздний market journal не является запасным источником.

## Dale Proof

### PROVEN

- Wellington diagnostic replay использовал исходный atomic bundle для
  `NZWN | 2026-08-22 | YES16`:
  - generation `20be1d07-ffa5-42a5-829f-3b0b1f5fdfee`;
  - token
    `88573185575679671155292421724362508827575127404336892985874458392152522915090`;
  - snapshot `2026-08-22T02:00:23Z`;
  - book hash `4f51be9deac1589e897c3f66a858fcccb8434c29`;
  - bid `0.59`, ask `0.97`, min size `5`, tick `0.01`.
- Downstream вернул тот же token, timestamp и hash; adapter reason
  `ATOMIC_CAUSAL_BOOK_EXACT_MATCH`; edge перестал быть
  `CAUSAL_BOOK_MISSING`.
- Негативные тесты отвергают другой generation, token, station-day, поздний
  snapshot и потерянную ссылку. Отсутствие exact match не включает fallback.
- Текущий полный suite: `6008 passed, 29 skipped, 180 subtests`.
- Техническая runtime boundary отделена от прежних событий:
  `server68-atomic-causal-book-link-v1-20260822T111650Z`,
  `2026-08-22T11:16:50Z`.
- Backup:
  `/opt/weather-hunt/backups/atomic-causal-book-link-v1-20260822T111617Z`.

### PARTIAL

- Техническая передача и запрет fallback доказаны тестами и диагностическим
  replay.
- Полная forward-приёмка пока `0/2`: после новой boundary ещё не получены два
  независимых естественных reached station-day со всем end-to-end lifecycle.

### NO_EVIDENCE / UNPROVEN

- Пока нет свежего доказательства `2/2` natural forward-case после boundary.
- Исторический Wellington не считается доказательством работы ремонта в
  будущем и не переписывается.

### CONTRADICTED

- Предположение, что Wellington book физически отсутствовал, опровергнуто:
  book находился в atomic bundle. Потеря была в downstream link.

## Что намеренно не менялось

Погодная модель, FULL/SIMPLIFIED, выбор корзины, thresholds, edge rules,
sizing, TP, owner, paper-entry, позиции, cohort и PnL не менялись.
Live, реальные orders, risk и Telegram выключены.

## Rollback

Остановить только edge path/timer, восстановить затронутые core/work/unit и
boundary из backup, удалить новый adapter только потому, что backup явно
фиксирует `WAS_ABSENT`, выполнить daemon-reload и вернуть прежние edge
path/timer. Торговые службы и позиции rollback не затрагивает.

## Вердикт

`PARTIAL`: ремонт технически доказан, но критерий готовности всего ТЗ останется
незакрытым до двух новых естественных событий после boundary.
