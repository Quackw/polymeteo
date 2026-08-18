# ТЗ: Causal Transaction Speed & Retry Upgrade v1

Дата фиксации: 2026-08-18

Статус: локальная реализация и регрессия доказаны; server68 canary ожидается

Режим: только paper/shadow; live trading, orders, risk и Telegram выключены

## 1. Зачем нужен ремонт

Текущая погодная модель уже умеет формировать причинный сценарий и выбирать
точный следующий градус. Основной обнаруженный разрыв находится между
наблюдением станции и своевременным созданием paper-позиции:

`station observation -> jump -> causal book -> heating assessment -> basket -> execution -> TP`

На свежем server68-аудите 148 station-jump строк дали задержку от station
observation до сохранённого стакана:

- медиана: 252 секунды;
- p90: 496 секунд;
- максимум: 666 секунд.

После этого отдельные consumers могут ждать следующего 15-минутного прохода.
Временное отсутствие heating/book identity сейчас способно превратиться в
окончательно обработанный отказ, хотя недостающие данные появляются позднее.

Цель ремонта — быстрее и надёжнее соединять уже существующие доказательства.
Это **не новая торговая формула и не усиление фильтров**.

## 2. Неприкосновенные условия

Реализация обязана соблюдать следующие правила:

1. Не добавлять новые погодные, ценовые, вероятностные или фазовые фильтры.
2. Не повышать существующие пороги confidence, edge, depth или freshness.
3. Не изменять basket selection: цена не выбирает корзину; exact-next и
   существующие запрещённые роли остаются без изменений.
4. Не превращать ранее допустимый кандидат в новый окончательный отказ.
5. Не переписывать старые Cycle 4/5/6, HKO, weather-first, fast-heating или
   exact-boundary состояния, позиции и результаты.
6. Не создавать исторические сделки или PnL задним числом.
7. Не смешивать official settlement, realized paper TP и open mark.
8. Не складывать overlapping strategies; station-day legs остаются одним
   экономическим риском.
9. Не включать live trading, реальные orders, risk mutation или Telegram.
10. Любой новый runtime-контур получает новую activation boundary и начинает
    только forward-only.

## 3. Что именно меняем

### 3.1. Immutable causal epoch bundle

Создать неизменяемый bundle для каждого station observation epoch:

- station и local date;
- station observed/received timestamps;
- authorized running maximum и источник authority;
- jump/request/observation identities;
- heating assessment именно этого epoch;
- remaining-gain receipt именно этого epoch;
- event/token/bucket identity;
- causal book snapshot и generation identity;
- quote capture timestamp;
- readiness status и причины ожидания/отказа.

`latest_assessment` разрешено оставить как быстрый указатель для интерфейса, но
он не может быть единственным источником для принятия решения. Consumer обязан
искать assessment по точному station epoch.

### 3.2. Bounded pending/retry lifecycle

Разделить причины на две категории.

Временные, допускающие retry:

- heating assessment ещё не создан;
- atomic/token identity ещё не выровнена;
- causal book generation ещё не доступна;
- producer временно занят;
- зависимый state ещё не дошёл до нужного epoch.

Такие случаи получают `PENDING_DEPENDENCY`, а не окончательный no-entry.

Терминальные причины:

- нечистая settlement authority;
- неправильный station/date/token;
- доказанный отказ прогрева;
- выбран не exact-next;
- стакан окончательно неисполняем;
- adaptive fill превышает frozen cap;
- цена не допускает предусмотренный TP;
- истёк bounded retry TTL.

Pending-кандидат пересматривается при приходе каждой отсутствующей зависимости
и safety-проходом. Рекомендуемый стартовый TTL: 10 минут от первого доступного
causal quote, максимум 20 попыток. TTL является технической защитой очереди, а
не торговым фильтром; истечение фиксируется отдельно как `TIMING_NO_EVIDENCE`.

Observation ID добавляется в terminal processed set только после:

- созданной paper-позиции;
- доказанного терминального отказа;
- честного истечения retry TTL.

### 3.3. Event-driven wakeup

Основной consumer должен просыпаться по изменениям:

- station-jump journal/capture;
- fast-heating epoch store;
- atomic passport/book generation.

Периодический timer сохраняется только как safety catch-up. Он не должен быть
основным способом входа. Требование: после готовности последней обязательной
зависимости решение должно начаться не позднее 15 секунд при нормальном VPS.

### 3.4. Sizing-reason compatibility

После погодного выбора adaptive execution должен считать обе причины
техническими sizing-причинами:

- `order_minimum_not_met`;
- `one_dollar_ask_not_fully_filled`.

Их наличие само по себе не блокирует кандидата. Adaptive executor заново
проверяет полный ask ladder, minimum shares, fees и cap `$5.25`. Любая другая
причина остаётся терминальной по существующему контракту.

### 3.5. Continuous TP observation

Открытые paper-позиции должны получать TP25/50/90 assessment по каждой новой
book generation для target token. Пятнадцатиминутный timer остаётся fallback.

TP считается исполненным только при timestamped bid, достаточной глубине для
полной позиции и frozen fee/slippage contract. Графиковая цена или mid не
являются доказательством выхода.

### 3.6. Append-only diagnostics

Каждое изменение lifecycle записывается в append-only journal:

- `PENDING_DEPENDENCY_CREATED`;
- `DEPENDENCY_ATTACHED`;
- `PENDING_RETRIED`;
- `ENTRY_FROZEN`;
- `TERMINAL_REJECTION`;
- `TIMING_NO_EVIDENCE`;
- `TARGET_REACHED`;
- `TP_EXECUTED`;
- `OFFICIAL_CLOSED`.

`latest.json` остаётся кратким снимком, но не может стирать исторические
причины предыдущего прохода.

## 4. Архитектурная форма

Создать отдельный forward-only orchestrator
`CAUSAL_TRANSACTION_ORCHESTRATOR_V1` или эквивалентное изолированное имя.

Он не переоценивает погоду и не выбирает новую стратегию. Его обязанности:

1. собрать causal epoch bundle;
2. дождаться bounded зависимостей;
3. передать готовый bundle существующему frozen basket selector;
4. передать выбранную корзину существующему adaptive execution engine;
5. сохранить paper receipt;
6. передать открытую позицию event-driven TP observer;
7. сохранить раздельные settlement/TP/mark результаты.

Существующие линии на первом этапе остаются без изменений и работают как
контроль. Новый orchestrator нельзя суммировать с ними экономически.

## 5. Метрики до/после

Обязательные метрики по каждому station epoch:

- station observed -> station received;
- station received -> heating ready;
- station observed -> causal book captured;
- last dependency ready -> decision started;
- decision started -> receipt persisted;
- total station observed -> paper receipt;
- pending attempts и pending duration;
- terminal rejection reason;
- missed TP generations;
- entry price move между causal book и decision time.

Главные агрегаты:

- median/p90/p99 общей задержки;
- доля pending, успешно восстановленных после retry;
- доля временных отказов, ошибочно ставших terminal — должна быть 0;
- число timely executable entries;
- число кандидатов, потерянных из-за server scheduling;
- CPU time, wall time, peak RAM/swap и queue depth.

## 6. Критерии приёмки

Ремонт принимается только если доказано всё ниже.

### Функционально

1. Assessment точного epoch находится даже после появления более нового
   `latest_assessment`.
2. Отсутствующая зависимость создаёт pending и затем entry после её появления.
3. Pending не создаёт дубликат при повторных path/timer wakeups.
4. Терминальный authority/token/heating отказ остаётся fail-closed.
5. Оба sizing-only reason проходят к adaptive executor.
6. Старый leg сохраняется, а новый exact-next создаётся только после
   разрешённого lifecycle transition.
7. TP spike с исполнимым bid/depth фиксируется даже между timer-проходами.
8. Official settlement, TP и open mark остаются раздельными.

### Регрессия

1. Все существующие тесты проходят без ослабления assertion/guard.
2. Добавлен replay старого поведения и нового поведения на одинаковых fixtures.
3. Число допустимых кандидатов не уменьшается из-за нового orchestrator.
4. Новые terminal rejection categories отсутствуют, кроме явного
   `TIMING_NO_EVIDENCE` после bounded TTL.
5. Старые state-файлы и activation boundaries побитово не меняются.

### Скорость

1. `last dependency ready -> decision started`: median <= 5 секунд,
   p90 <= 15 секунд.
2. Consumer не ждёт 15-минутного timer при нормальной path-доставке.
3. Новая нагрузка не вызывает OOM, swap storm или задержку первичных weather и
   ladder collectors.

### Доказательство

1. Targeted tests и полный local suite — 0 failed.
2. Dale Proof отдельно для кода и server runtime.
3. Server backup, narrow deploy, canary, rollback command и hash identity.
4. Fresh activation boundary; все старые IDs baseline-only, 0 backfill entries.
5. Минимум один свежий pending->ready или direct-ready runtime receipt до
   объявления runtime-механики `PROVEN`.

## 7. Этапы внедрения

1. Снять неизменяемый pre-repair latency/rejection baseline.
2. Реализовать epoch store и pending state machine локально.
3. Добавить event-driven wakeups и append-only diagnostics.
4. Подключить adaptive sizing compatibility.
5. Подключить event-driven TP observer.
6. Прогнать targeted tests, historical replay только для регрессии и полный
   suite. Historical replay не считается PnL-доказательством.
7. Развернуть отдельный server68 canary с новой activation boundary.
8. Сравнивать старый и новый контуры forward-only на одних событиях.
9. После достаточной выборки решить, заменяет ли orchestrator старые scheduling
   линии. До этого старые контуры не удалять.

## 8. Rollback

Rollback обязан быть механическим:

- остановить/disable только новый path/timer/service;
- вернуть server files из узкого backup;
- сохранить canary state/journal как исследовательский артефакт;
- не откатывать и не редактировать старые стратегии или позиции;
- подтвердить, что primary collectors и прежние paper-линии продолжают работу.

## 9. Что даст апгрейд

Апгрейд не обещает прибыль и не делает модель смелее. Он устраняет ситуацию,
когда уже существующий погодный edge погибает внутри нашей инфраструктуры.

Ожидаемый практический результат:

- меньше потерянных переходов из-за рассинхрона;
- решение сразу после готовности данных, а не через 15 минут;
- честные retry вместо ложного окончательного отказа;
- больше исполнимых paper-входов без ослабления защиты;
- сохранение кратких TP-окон;
- понятный ответ по каждому пропуску: данных не было, модель отказала или
  инфраструктура опоздала.

Прибыльность остаётся `UNPROVEN` до независимых forward-only закрытий.
