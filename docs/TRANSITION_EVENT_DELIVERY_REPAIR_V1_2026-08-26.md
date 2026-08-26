# Transition Event Delivery Repair V1 — 2026-08-26

## Итог

Статус реализации и установки: `PROVEN`.

Статус естественного forward-доказательства после новой границы: `PROVEN`.

Ремонт не меняет модель, вероятности, фильтры, sizing, комиссии, TP,
station-day owner, существующие позиции или исторический PnL.

## Причина дефекта

Atomic request имел идентификатор, построенный из station/date/старого и
нового максимума/часов захвата, но не имел отдельной доказуемой identity
перехода `reached -> exact-next target`.  Downstream observer/card health
считал только receipts/cards и не сверял их с множеством валидных atomic
transition events.  Поэтому отсутствие карточки не имело отдельного
`delivery_gap`, а несколько ступеней одного station-day нельзя было строго
замкнуть по общей identity.

## Ремонт

Для каждого нового запроса теперь фиксируются:

`station + local_date + reached_temperature + target_temperature + source_event_id`

и детерминированный `transition_event_id`.  Он же является `request_id`.
Повтор одного события получает тот же идентификатор; новая достигнутая ступень
получает новый.

Atomic worker проверяет хеш identity. Legacy v1 requests принимаются только
для совместимости с уже стоявшей очередью и не переписываются.

Receipt и Canary card несут одну цепочку:

`transition_event_id / source_event_id / generation_id / token_id / book_hash`.

Book/atomic/model clocks должны быть не позже `decision_at_utc`. Несовпадение
identity или времени даёт `NO_EVIDENCE`, без позднего стакана, соседнего token
или fallback.

Canary health теперь публикует:

- `valid_atomic_transitions`;
- `transition_requests_created`;
- `transition_cards_created`;
- `delivery_gaps` и строки с отдельным `reason_code`.

Rejected shadow receipt теперь также создаёт видимую неэкономическую Canary
card с `delivery_status=NO_EVIDENCE`, поэтому кандидат не исчезает молча.

## RKPK regression

Синтетический причинный regression для `RKPK / 2026-08-26` доказал:

- reached `33°C` -> отдельный request `33 -> 34`;
- reached `34°C` -> отдельный request `34 -> 35`;
- повтор `34°C` -> тот же request id, нового request/card нет;
- обе независимые ступени -> две отдельные Canary cards;
- `delivery_gaps = 0`;
- экономических действий `0`.

Фактического RKPK request за эту дату в старом Server68 journal нет. Поэтому
Пусан остаётся диагностическим старым случаем; PnL задним числом не создавался.

## Тесты и установка

- профильные тесты: `72 passed`;
- полный suite: `6249 passed, 29 skipped, 180 subtests passed`;
- новая forward boundary:
  `TRANSITION_EVENT_DELIVERY_IDENTITY_V1_20260826T141836Z`;
- activation UTC: `2026-08-26T14:18:36Z`;
- старые atomic bundles до ремонта: `6955`, только диагностика;
- Server68 runtime identity: `279/279 PROVEN`;
- после canary: `new_entries=0`, `position_count=48`, `owner_count=48`,
  `live_order_mutations=0`;
- `systemctl --failed`: `0`;
- резервная копия:
  `/opt/weather-hunt/backups/transition-delivery-v1-20260826T141836Z`.

Первый естественный transition после boundary должен дать полную трассу:

`reached receipt -> atomic snapshot -> transition request -> Canary card -> paper ENTER/REJECT`.

Естественный forward-цикл после границы дал `3` валидных atomic transition,
`3` requests, `3` Canary cards и `0 delivery_gaps`. LLBG `33 -> 34`
полностью доказал model/exact-token/book/$1 execution и был корректно отклонён
paper-мостом как `STATION_DAY_OWNER_ALREADY_EXISTS`. LTFM `28 -> 29` и UUWW
`17 -> 18` дошли до видимых `NO_EVIDENCE` cards из-за отсутствия причинного
heating/P(next), то есть больше не исчезли молча. Trading mutations: `0`.
