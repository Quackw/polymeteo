# ТЗ: Canonical Replacement & Causal Integrity Repair v1

Дата: 21 августа 2026 года
Основание: восемь официальных закрытий канонического владельца за 20 августа
Приоритет: P0 — достоверность жизненного цикла paper-позиции
Режим: paper-only, forward-only, live/orders/risk/Telegram выключены

## 1. Цель ремонта

Сохранить действующую торговую гипотезу — раньше рынка замечать продолжающийся
прогрев и выбирать exact-next корзину — но устранить техническую потерю между
новым погодным достижением и экономическим владельцем позиции.

После ремонта система должна для каждого нового reached:

1. сохранить причинное погодное наблюдение;
2. независимо выбрать exact-next без использования цены;
3. атомарно получить книги старого и нового токена одного поколения;
4. доказать, возможен ли полный paper-выход из старой позиции;
5. либо выполнить одну последовательную paper-замену, либо записать точную
   проверяемую причину отказа;
6. никогда не создавать второго владельца station-day;
7. не терять решение молча.

## 2. Что доказали случаи 20 августа

### PROVEN

- Амстердам, Кейптаун, Милан и Джидда: source/selector создавали следующие
  exact-next кандидаты, но canonical owner оставался в ранней корзине.
- Джидда: цепочка reached34→39 и кандидаты YES35→39 сохранены; выигрышная
  YES39 не стала канонической позицией.
- Амстердам: YES22 имела причинный вход около 15¢ и поздний исполнимый bid
  99.9%, но owner остался в YES19.
- Нью-Йорк: вход использовал существенно запоздавшее наблюдение, receipt clock
  и local day phase не согласованы.
- Кейптаун: сохранён crossed book, где лучший ask ниже лучшего bid.
- Карачи: контрольный положительный случай — exact-next32 совпал с official
  maximum и дал доказанные TP25/TP50.

### Не доказано

- что любая новая ступень обязательно должна заменять старую;
- что все старые позиции можно было полностью закрыть по реальному bid/depth;
- что Хельсинки18 и Париж26 имели допустимый причинный вход;
- что изменение формулы прогрева улучшит прибыль.

Следовательно, ремонтируется транспорт, идентичность, исполнение и lifecycle,
а не погодная формула.

## 3. Неприкосновенные ограничения

Запрещено в рамках этого ремонта:

- менять heating verdict, remaining heat и городские коэффициенты;
- менять exact-next selector или правила округления корзин;
- добавлять ценовые, вероятностные, временные или городские фильтры;
- менять minimum 5 shares, базовый бюджет `$1` и действующий paper cost cap;
- менять TP25/50/90;
- менять settlement authority;
- пересчитывать исторические позиции как новые forward-сделки;
- смешивать realized paper TP, open mark и official settlement;
- складывать результаты overlapping strategies;
- включать live trading, реальные orders, risk или Telegram.

Любая новая логика сначала работает как:

```text
paper_only=true
shadow_only=true
decision_influence=false
new_economic_entries=false
```

## 4. Область ремонта

Ремонт состоит из четырёх независимых линий. Нельзя активировать две линии
одной runtime boundary.

### Линия A — Atomic Replacement Receipt v1

На каждый новый exact-next proposal создать неизменяемую квитанцию замены.

Идентичность:

```text
station
local_date
event_slug
economic_event_id
owner_position_id
old_receipt_id
old_token_id
new_proposal_id
new_token_id
signal_generation_id
authority_generation_id
book_generation_id
replacement_attempt_id
```

Один `replacement_attempt_id` должен быть детерминированным хешем
station-day, старой позиции, нового proposal и поколения книги. Повторный
запуск не создаёт второй attempt.

Атомарная книга обязана содержать в одном generation:

- старый токен: bid ladder, depth, timestamp, hash;
- новый токен: ask ladder, depth, timestamp, hash;
- возраст обеих книг относительно causal clock;
- число оставшихся старых shares;
- исполнимую выручку полного старого выхода;
- новые shares, VWAP, fee, slippage и total cost;
- minimum shares и cost-cap result.

Допустимые конечные статусы:

```text
REPLACEMENT_READY
REPLACED
OLD_EXIT_NOT_FULLY_EXECUTABLE
NEW_ENTRY_NOT_FULLY_EXECUTABLE
BOOK_GENERATION_MISMATCH
STALE_BOOK
INVALID_BOOK
OWNER_CONFLICT
PROPOSAL_SUPERSEDED
REPLACEMENT_EXPIRED
REPLACEMENT_ERROR
```

Молчаливое исчезновение запрещено.

### Линия B — Causal Clock & Freshness Integrity v1

Разделить и никогда не подменять:

```text
source_observed_at_utc
source_received_at_utc
proposal_created_at_utc
book_observed_at_utc
execution_attempted_at_utc
entry_filled_at_utc
```

Для каждого события рассчитывать:

```text
source_transport_lag_seconds
observation_to_proposal_seconds
proposal_to_book_seconds
book_to_execution_seconds
observation_to_entry_seconds
```

`local_day_phase` вычисляется только из station timezone и
`source_observed_at_utc`. Время обработки или запуска отчёта не имеет права
менять фазу дня.

На первом этапе несогласованность времени не блокирует paper-entry. Она
создаёт видимый `CAUSAL_CLOCK_ERROR` и отдельный shadow-вердикт. Только после
независимой forward-когорты можно обсуждать право такого сигнала влиять на
решение.

Отдельный тестовый образец: KLGA 20 августа. Система обязана показать
наблюдение 16:22 UTC, вход 20:16 UTC, получение следующего дня и неверную
историческую фазу как диагностическую ошибку, не переписывая исход сделки.

### Линия C — Book Integrity v1

Перед использованием книги как доказательства исполнения проверять:

- bid и ask принадлежат одному token и generation;
- timestamps не из будущего относительно capture;
- цены находятся в допустимом диапазоне;
- размеры конечны и неотрицательны;
- ladders монотонны;
- `best_bid <= best_ask`;
- hash воспроизводится из нормализованной книги;
- есть достаточная глубина для заявленного VWAP;
- minimum 5 shares рассчитан из лестницы, а не из одной отображаемой цены.

Crossed book получает `INVALID_BOOK_CROSSED`. Он может сохраняться для
диагностики, но не считается доказательством входа, выхода или TP.

Критически важно: ошибка аналитической квитанции не блокирует уже разрешённый
старым путём paper-entry. Она создаёт `BOOK_INTEGRITY_ERROR` и попадает в
health/report. После доказанной отдельной активации единый execution engine
сможет использовать этот контракт канонически.

Отдельный тестовый образец: FACT 20 августа, ask 0.1¢ при bid 3¢.

### Линия D — Proposal Arbitration Trace v1

Причина `alternative_proposal_not_selected` недостаточна. Для каждого
station-day журнал обязан сохранить:

- полный набор конкурирующих proposal;
- их producer и proposal class;
- выбранный canonical proposal;
- неизменяемый порядок приоритетов;
- причину победы одного и отказа каждого другого;
- было ли предложение replacement либо новой независимой позицией;
- ссылку на текущего economic owner;
- запрет лабораториям занимать station-day.

Labs могут публиковать только `LAB_PROPOSAL` и не могут менять canonical
proposal, owner, replacement или PnL.

## 5. Канонический алгоритм замены

```text
NEW_REACHED_OBSERVED
  -> EXACT_NEXT_SELECTED
  -> REPLACEMENT_PROPOSED
  -> ATOMIC_OLD_AND_NEW_BOOK_CAPTURED
  -> OLD_FULL_EXIT_SIMULATED
  -> NEW_FULL_ENTRY_SIMULATED
  -> SINGLE_OWNER_CHECKED
  -> REPLACEMENT_READY
  -> PAPER_EXIT_OLD
  -> PAPER_ENTRY_NEW
  -> OWNER_POINTER_MOVED
  -> REPLACED
```

Атомарность экономического перехода:

- если старый выход или новый вход не доказан, состояние owner не меняется;
- нельзя сначала закрыть старую позицию, а потом обнаружить невозможность
  нового входа;
- нельзя сначала открыть новую, оставив старую активной;
- при сбое записи после симуляции повторный запуск восстанавливает тот же
  attempt, а не создаёт дубликат;
- старая позиция и новая позиция связываются `replacement_chain_id`;
- official settlement каждой фактически удержанной части сохраняется отдельно.

## 6. Финансовый контракт

Для старого выхода:

```text
old_remaining_shares
old_exit_vwap
old_exit_fee
old_exit_slippage
old_exit_proceeds
old_realized_replacement_pnl
```

Для нового входа:

```text
new_shares
new_entry_vwap
new_entry_fee
new_entry_slippage
new_total_cost
adaptive_size_used
minimum_5_shares_met
paper_cost_cap_met
```

Отчёт всегда показывает раздельно:

- realized replacement exit;
- realized paper TP;
- open executable mark;
- official settlement;
- capital invested;
- итог каждой физической позиции;
- итог replacement chain без двойного счёта.

## 7. Этапы реализации

### Stage 0 — Baseline и freeze

До изменений зафиксировать:

- branch, HEAD и dirty worktree;
- runtime identity и systemd arguments;
- activation boundaries;
- active/closed positions и economic owners;
- текущие причины всех replacement отказов;
- CPU/RAM/swap/disk;
- targeted и полный test baseline;
- backup contracts, state, journals и runtime configuration.

Создать replay fixtures минимум для:

- OPKC32 — правильный вход без замены;
- EHAM19→22 — несколько последовательных reached;
- OEJN35→39 — длинная цепочка;
- LIMC28→29 — отсутствие доказанного старого выхода;
- FACT crossed book;
- KLGA stale causal clock;
- EFHK model rejection;
- LFPB cost-cap rejection.

### Stage 1 — Read-only replacement receipt

Добавить квитанцию и журнал, не меняя owner. Она должна воспроизвести, что
система сделала бы, и точно объяснить каждый отказ.

Приёмка:

- ноль новых экономических позиций;
- решение старого owner не изменилось;
- повторный запуск не создаёт дубликаты;
- все восемь fixtures получают конечный статус;
- EHAM/OEJN показывают возможные и невозможные участки цепочки отдельно;
- два естественных canary;
- Dale Proof.

### Stage 2 — Read-only clock и book integrity

Добавить диагностические ошибки времени и книги. Ничего не блокировать.

Приёмка:

- KLGA воспроизводимо получает `CAUSAL_CLOCK_ERROR`;
- FACT получает `INVALID_BOOK_CROSSED`;
- корректный OPKC book проходит;
- число paper-entry до и после совпадает;
- два естественных canary и Dale Proof.

### Stage 3 — Shadow replacement state machine

Воспроизводить альтернативную цепочку только в shadow. Сравнивать старый hold
и возможную replacement-chain без изменения canonical owner.

Приёмка:

- один shadow owner на station-day;
- полный replay из append-only journal;
- восстановление после прерванной записи;
- ни один LAB_PROPOSAL не становится economic position;
- финансовые линии не смешиваются;
- минимум 20 независимых replacement attempts либо достаточная заранее
  определённая выборка для технической надёжности;
- profitability остаётся отдельным недоказанным утверждением.

### Stage 4 — Canary без экономических полномочий

Установить код на runtime выключенным, затем включить только запись и shadow
state machine отдельной boundary.

Два canary:

1. естественный reached без возможности старого выхода — явный отказ;
2. естественный reached с полной книгой — `REPLACEMENT_READY`, но без изменения
   owner.

### Stage 5 — Отдельное будущее переключение owner

В это ТЗ не входит автоматическое включение. Оно разрешается только после
отдельного решения, backup и новой activation boundary, если доказаны:

- корректность не менее 20 независимых попыток;
- ноль дубликатов;
- ноль второго owner;
- ноль silent loss;
- устойчивый replay;
- стабильный runtime;
- совпадение старого поведения там, где replacement не требуется;
- отсутствие снижения числа исходных paper-entry из-за receipt/reporting.

## 8. Обязательные тесты

### Модульные

- детерминированный `replacement_attempt_id`;
- идемпотентная повторная обработка;
- полный VWAP старого выхода;
- недостаточная bid depth;
- полный VWAP нового входа;
- minimum 5 shares и adaptive sizing;
- cost cap;
- crossed book;
- generation mismatch;
- stale timestamps;
- future timestamps;
- station/date/token mismatch;
- Celsius exact degree;
- Fahrenheit native range;
- local timezone/day phase;
- ошибка receipt остаётся fail-open для старого paper-entry.

### Интеграционные

- reached создаёт selector proposal без цены;
- proposal ledger передаёт ровно один canonical proposal;
- owner не переоценивает погоду;
- execution не выбирает градус;
- replacement использует одну атомарную пару книг;
- ошибка между exit simulation и commit не создаёт половинчатое состояние;
- replay восстанавливает тот же owner и chain;
- labs остаются read-only;
- settlement закрывает только реально оставшиеся shares.

### Регрессионные

- OPKC сохраняет исходный вход32 и TP;
- EFHK rejection не превращается задним числом в entry;
- LFPB cost-cap rejection не ослабляется;
- EHAM/OEJN получают видимую replacement chain;
- KLGA не считается свежим только из-за позднего process time;
- FACT crossed book не доказывает прибыль.

## 9. Метрики и ежедневный отчёт

Добавить:

```text
reached_events_total
replacement_proposals_total
replacement_ready_total
replacement_completed_total
old_exit_not_executable_total
new_entry_not_executable_total
generation_mismatch_total
stale_book_total
invalid_book_total
owner_conflict_total
replacement_error_total
silent_replacement_loss_total
observation_to_replacement_ready_ms
replacement_ready_to_commit_ms
```

Для каждого уменьшения количества обязательна конкретная причина.
`silent_replacement_loss_total` должен быть равен нулю.

## 10. Dale Proof каждого этапа

Каждое утверждение получает один из статусов:

- `PROVEN` — прямой свежий воспроизводимый сигнал;
- `PARTIAL` — часть цепочки доказана;
- `NO_EVIDENCE / UNPROVEN` — данных недостаточно;
- `CONTRADICTED` — свежие данные противоречат утверждению.

Обязательные утверждения для проверки:

1. Новый код не изменил heating и selector.
2. Receipt не изменил количество старых paper-entry.
3. Labs не получили экономических полномочий.
4. Один station-day имеет одного owner.
5. Повторный запуск не создаёт новую replacement.
6. Crossed/stale/mismatched book видны и не считаются доказательством.
7. Runtime использует проверенный revision.
8. Live/orders/risk/Telegram остаются выключенными.

## 11. Backup, activation и rollback

Перед каждым runtime изменением:

- узкий backup кода, unit-файлов, environment, contracts, owner state и
  append-only journals;
- manifest с sha256;
- отдельная activation boundary только для одной линии;
- два canary;
- проверка CPU/RAM/swap/disk;
- обновление HANDOFF_CURRENT.

Rollback:

- выключить только новую shadow/receipt boundary;
- восстановить прежний unit/config из узкого backup;
- не откатывать и не переписывать owner journal;
- новые append-only события оставить как диагностический архив;
- подтвердить, что старый paper lifecycle продолжил работу.

## 12. Критерий завершения ремонта

Ремонт технически завершён, когда:

- каждый новый reached получает конечный replacement status;
- молчаливые потери равны нулю;
- старый и новый token имеют same-generation execution evidence;
- один station-day имеет одного economic owner;
- replay полностью восстанавливает replacement chain;
- receipt/reporting не блокируют исходный paper-entry;
- crossed, stale и mismatched books видимы;
- старые позиции не удалены и корректно сопровождаются;
- два естественных canary прошли;
- полный обоснованный suite чистый;
- runtime health стабилен;
- Dale Proof не содержит CONTRADICTED по safety-инвариантам.

Экономическая эффективность replacement остаётся отдельной модельной
гипотезой. Её можно оценивать только на новой forward-когорте, не переписывая
20 августа и не выдавая исторический replay за доказательство прибыли.
