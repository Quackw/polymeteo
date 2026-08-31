# Transition V2 natural paper bridge — prepared disabled

## Простой итог

Построен один узкий мост:

`PROVEN Canary 1 → FULL_CONTROL VALUE_PASS → один station-day owner → paper fill`.

Репозиторный контракт моста остаётся `PREPARED_DISABLED`. Поэтому новая
естественная позиция ещё не открывается. Это подготовка к отдельной paper-only
границе, а не её активация.

SIMPLIFIED_SHADOW сохраняется рядом только для сравнения и не может создать
owner, спасти отклонённый FULL_CONTROL или сложить свой результат с основной
линией.

## Что реализовано

- Введён отдельный fail-closed контракт с первой фазой ровно одной новой
  позиции и отдельной будущей multi-station фазой без глобального лимита.
- Вход принимает только полностью доказанную карточку
  `transition_v2_canary1_card_v2`.
- Обязательны все стадии: source, heating, reached, paired P(next), exact-next,
  causal book, execution, fee, value, journal и operator card.
- Экономическая identity связывает `station + local_date`; причинная identity
  дополнительно сохраняет reached event, generation, token, book hash и clock.
- Цена не запрашивается повторно. Мост копирует только уже доказанные shares,
  VWAP, fee и total cost из причинной карточки.
- Отсутствие или несовпадение identity даёт явный отказ без fallback.
- Существующие карточки можно заморозить как baseline; повторная обработка
  идемпотентна.
- State защищён SHA-256 integrity и разделяет open mark, realized paper TP и
  official settlement. При создании позиции все три значения пусты и не
  смешиваются.

## Что намеренно не сделано

- Репозиторный контракт не активирован.
- Runtime Server68/Server174 не менялся.
- Новая activation boundary не создавалась.
- Естественная paper-позиция не открывалась.
- Полный mark/TP/official lifecycle новой естественной позиции ещё не доказан;
  его механика ранее доказана только isolated Canary 2.
- Формулы FULL/SIMPLIFIED, bucket, threshold/value policy, sizing,
  normalization, TP, существующий owner, позиции, cohort и PnL не менялись.
- Live, реальные orders, production risk и Telegram остаются выключенными.

## Canary и тесты

- Два искусственных canary под штатным выключенным контрактом:
  `2/2 PROVEN`, owner mutations `0`, paper-position mutations `0`.
- Изолированный тест активного контракта создаёт ровно один FULL_CONTROL owner
  и одну paper-позицию из замороженного стакана.
- SIMPLIFIED не получает экономического влияния.
- Проверены: disabled mode, baseline, activation clock, duplicate, single
  position cap, generation/book mismatch, FULL rejection, state integrity и
  unsafe contract.
- Targeted: `25 passed`.
- Full suite: `6104 passed, 29 skipped, 180 subtests`, failures `0`.

## Dale Proof

### PROVEN

- Узкий bridge-код существует и тестово создаёт ровно одного owner только при
  явном активном test contract.
- Штатный контракт `PREPARED_DISABLED` не может создать owner или позицию.
- Два искусственных canary дали нулевое экономическое влияние.
- Подмена generation/book и ценовой fallback невозможны в проверенном scope.
- SIMPLIFIED не влияет на решение FULL и не складывается с ним.

### PARTIAL

- Paper lifecycle mechanics уже проверены isolated Canary 2, но естественный
  runtime lifecycle ещё не проходил через новый мост.

### UNPROVEN

- Первая естественная новая позиция после будущей boundary.
- Mark/TP/official closeout этой позиции.
- Realized paper PnL и прибыльность Transition V2.

### CONTRADICTED

- Утверждение, что новая paper-линия уже включена: штатный контракт прямо
  запрещает activation, owner creation и paper entry.

Вердикт: `PARTIAL — BRIDGE_PREPARED_DISABLED`.

## Следующая отдельная граница

Перед естественной Canary необходимо отдельно:

1. сделать узкий backup runtime/config/state;
2. зафиксировать baseline всех существующих card id;
3. создать timestamped paper-only boundary;
4. заменить только bridge contract на
   `ACTIVE_SINGLE_NATURAL_CANARY` с максимумом одной позиции;
5. провести два технических canary без естественной позиции;
6. дождаться одной новой post-boundary FULL_CONTROL VALUE_PASS карточки;
7. сопроводить ровно одну позицию до mark/TP либо official closeout;
8. выполнить Dale Proof;
9. только после успешного natural lifecycle создать отдельную multi-station
   boundary и снять глобальный cap, сохранив один owner на station-day.

Rollback до естественной позиции: вернуть disabled contract. После создания
позиции rollback обязан сохранить её для closeout и запретить только новые
entries; удалять или переписывать позицию нельзя.
