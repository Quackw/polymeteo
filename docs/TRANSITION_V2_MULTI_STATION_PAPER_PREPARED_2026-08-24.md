# Transition V2 multi-station paper — prepared, waiting natural evidence

## Простой итог

Убран архитектурный глобальный запрет, при котором одна открытая natural
paper-позиция блокировала все остальные города. Код теперь поддерживает:

`N независимых station-day → N независимых FULL_CONTROL owner/positions`.

При этом неизменно:

`один station + local_date → максимум один economic owner`.

Штатный контракт остаётся `PREPARED_DISABLED`. Runtime не активирован, поэтому
это доказанная техническая возможность, но ещё не естественная paper-когорта.

Добавлен файловый runner существующего Canary 1 journal. При первом запуске в
disabled режиме он автоматически замораживает все уже существующие card IDs
как baseline. Запуск активного контракта без такого state запрещён. После
restart runner обрабатывает только новые card IDs и не создаёт дубликаты.

## Двухфазная активация

Мост различает три явных состояния:

1. `PREPARED_DISABLED` — owner и entry запрещены;
2. `ACTIVE_SINGLE_NATURAL_CANARY` — максимум одна новая естественная позиция;
3. `ACTIVE_MULTI_STATION_DAY` — глобального лимита позиций нет, но station-day
   owner остаётся уникальным.

Переход сразу из disabled в multi запрещён операционным ТЗ. Сначала требуется
одна естественная canary и доказательство её owner/fill/lifecycle, затем
отдельная boundary для multi.

## Сохранённые инварианты

- Только `FULL_CONTROL VALUE_PASS` получает экономическое право.
- `SIMPLIFIED_SHADOW` сохраняется для сравнения, не создаёт owner и не влияет
  на FULL.
- Карточка должна быть полностью `PROVEN` после activation boundary.
- Identity совпадает по station/date/generation/token/book hash.
- Новый/ближайший/поздний стакан не запрашивается; fallback отсутствует.
- Используются уже доказанные shares, VWAP, minimum-size normalization, fee и
  total cost.
- Повтор карточки и restart не создают новый owner.
- Mark, realized paper TP и official hold result хранятся раздельно для каждой
  позиции.
- Lifecycle recorder не выбирает TP и не запрашивает рынок: он принимает
  только отдельное заранее доказанное событие существующего paper lifecycle.
- Live/order mutations во всех проверенных сценариях равны нулю.

## Проверенные сценарии

- `2` разных station-day → `2` owner;
- `5` разных station-day → `5` owner;
- два перехода одного station-day → `1` owner;
- replay и restart → `0` новых owner;
- высокий SIMPLIFIED при отклонённом FULL → `0` owner;
- generation/token/book-hash mismatch → fail closed;
- pre-boundary и baseline cards → `0` owner;
- закрытие одной позиции не меняет вторую;
- две открытые позиции имеют отдельные executable marks;
- realized TP, open mark и official hold result не складываются внутри
  позиции;
- lifecycle replay идемпотентен;
- unsafe disabled contract и повреждённый state fail closed.

Targeted suite: `37 passed`.

Full suite: `6116 passed, 29 skipped, 180 subtests`, failures `0`.

## Dale Proof capsule

claim: несколько независимых подходящих station-day могут получить отдельные
FULL_CONTROL paper-owner, сохраняя один owner на station-day и нулевые live
мутации.

verified scope: чистая локальная реализация revision текущего commit, pure
state processing и regression tests; runtime activation не выполнялась.

verdict: `PARTIAL / WAITING_NATURAL_EVIDENCE`.

atomic claims:

- multi-station owner isolation — `PROVEN` — сценарии 2/2 и 5/5;
- duplicate protection — `PROVEN` — replay, restart и второй transition того
  же station-day не создают owner;
- causal-book identity — `PROVEN` в тестовом scope — generation/token/book
  hash mismatch отклоняются без fallback;
- paper lifecycle — `PROVEN` в изолированном state scope — MARK, TP и official
  closeout меняют только указанную позицию;
- PnL separation — `PROVEN` в изолированном scope — open mark, realized TP и
  official hold result раздельны;
- FULL/SIMPLIFIED isolation — `PROVEN` — только FULL может получить owner;
- zero LIVE mutations — `PROVEN` для нового модуля и тестов; runtime не
  менялся;
- natural forward evidence — `UNPROVEN` — post-boundary естественной позиции
  ещё нет.

primary signal: targeted `37 passed`, full suite `6116 passed`; штатный
контракт всё ещё запрещает activation/owner/paper entry.

contradictions: нет в проверенном scope.

coverage boundary: Server68/Server174 не развёртывались и не переключались;
реальная natural paper position и её полный жизненный цикл отсутствуют.

next decisive check: отдельная single-canary activation boundary и одна новая
естественная FULL_CONTROL VALUE_PASS карточка с owner → fill → lifecycle.

## Влияние на прибыль

Сейчас — никакого: новых позиций и PnL нет. После двухфазной активации изменение
уберёт только ненужную конкуренцию разных station-day и позволит собрать
неотобранную естественную paper-выборку. Оно не повышает вероятность модели и
не гарантирует прибыль.
