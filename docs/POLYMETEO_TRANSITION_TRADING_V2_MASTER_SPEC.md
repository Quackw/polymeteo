# Polymeteo Transition Trading V2

## Final Master Specification

## 0. Главная задача

Перевести Polymeteo с торговли предполагаемым финальным максимумом дня на торговлю **следующим температурным переходом после фактически подтверждённого прогрева**.

Старая логика:

`forecast → предполагаемый финальный градус → дешёвая ранняя корзина → position`

Новая логика:

`наблюдение → подтверждённый прогрев → reached → P(next) → exact-next → execution → value → entry`

Главный принцип:

> Мы не угадываем утром финальный градус. До фактического прогрева позиции нет. После начала прогрева система оценивает вероятность ближайшего следующего температурного перехода и пытается купить его только пока рынок ещё не полностью переоценил новый погодный факт.

Пример:

```text
30 → 32 → 33°C

33°C = PROVEN REACHED

вопрос системы:
дойдёт ли станция с 33°C до 34°C?

а не:
какой вообще будет финальный максимум дня?
```

---

# 1. Новая экономическая когорта

Создать отдельную:

`TRANSITION_TRADING_V2`

с собственной forward-only activation boundary.

До boundary:

- старые позиции не менять;
- старые позиции не удалять;
- старый PnL не пересчитывать;
- старые стратегии продолжают закрываться по своим контрактам.

После boundary только Transition Trading V2 имеет право создавать новые канонические paper economic positions для соответствующего нового пути.

Никакого backfill экономических сделок.

Исторические данные разрешено использовать только для:

- calibration;
- regression;
- control cases;
- исследования.

---

# 2. Safety перед реализацией

Перед первой записью агент обязан:

1. Полностью прочитать актуальные handoff.
2. Проверить:
  - worktree;
  - branch;
  - HEAD;
  - git status;
  - runtime path;
  - runtime identity;
  - topology.

3. Найти фактический канонический рабочий контур.
4. Не писать в старый/detached worktree.
5. Зафиксировать baseline dirty package.
6. Создать recoverable snapshot.
7. Не выполнять:
  - reset;
  - clean;
  - checkout поверх dirty package;
  - удаление согласованных файлов.

8. Перед server deployment сделать backup заменяемых файлов.

Live trading:

`DISABLED`

Real orders:

`DISABLED`

Production risk:

`DISABLED`

Telegram decision influence:

`DISABLED`

---

# 3. Не переписывать уже доказанную инфраструктуру

Перед созданием нового компонента агент должен найти существующий аналог.

Переиспользовать, где возможно:

- City Passport v2;
- City DNA;
- station identity;
- source passports;
- FAST observations;
- strict observations;
- source conflict logic;
- peak timing;
- reached-next;
- causal transaction;
- order books;
- owner/conflict gate;
- replacement;
- TP;
- official closeout;
- accounting;
- operator portfolio.

Не создавать второй параллельный источник истины без необходимости.

---

# 4. Каноническая архитектура

Для каждого `station-day`:

```text
CITY PASSPORT
      ↓
SOURCE STATE
      ↓
HEATING STATE
      ↓
REACHED
      ↓
TRANSITION MODEL
      ↓
P(next)
      ↓
EXACT-NEXT
      ↓
EXECUTION
      ↓
VALUE
      ↓
OWNER
      ↓
PAPER ENTRY
      ↓
POSITION LIFECYCLE
      ↓
KEEP / REPLACE / TP / SETTLEMENT
```

Каждое решение должно быть причинно связано с предыдущим.

---

# 5. EARLY_FORECAST_VALUE отключить экономически

После activation boundary:

```text
EARLY_FORECAST_VALUE:
    economic_entry = false
    owner_creation = false
    position_creation = false
```

Forecast может продолжать рассчитываться.

Но forecast не может самостоятельно создать:

- candidate economic owner;
- paper entry;
- replacement;
- position.

Дешёвая цена не является сигналом.

---

# 6. WATCHING

Начало station-day:

```text
STATE = WATCHING
POSITION = NONE
OWNER = NONE
```

Система продолжает собирать:

- прогнозы;
- observations;
- source health;
- order books;
- City Passport;
- cloud;
- precipitation;
- wind;
- timing;
- model data.

Но ничего не покупает.

---

# 7. Source Observation Contract

Для каждого наблюдения сохранять минимум:

```text
station_id
market_id
market_date
timezone
source
temperature
units

observed_at
received_at
source_latency

previous_temperature
local_day_max
previous_local_day_max
is_new_day_max

evidence_grade
provenance
```

`observed_at` и `received_at` никогда не смешивать.

---

# 8. Settlement Station Identity

Каждое observation должно доказать:

`market → settlement station → observation`

Если observation относится не к settlement station:

```text
SOURCE_STATE = INVALID
REASON = STATION_MISMATCH
```

Экономический путь блокируется.

---

# 9. Source Agreement State

Использовать минимум:

```text
ALIGNED
FAST_LEADS
STALE
CONFLICT
INVALID
```

## ALIGNED

Сопоставимые свежие источники согласованы.

Продолжаем.

## FAST_LEADS

Быстрый источник первым фиксирует новый максимум.

Например:

```text
FAST:
33°C observed 10:46

STRICT:
32°C observed 10:15
```

Это не конфликт.

Если доказаны:

- station;
- date;
- units;
- freshness;
- timestamp;
- физическая правдоподобность;

FAST_LEADS имеет право двигать новую стратегию дальше.

Не ждать STRICT автоматически.

## STALE

Старый source не считается голосом против свежего.

## CONFLICT

Сопоставимые свежие observations существенно противоречат друг другу.

Результат:

```text
WAITING_SOURCE_CONFIRMATION
```

## INVALID

Неправильная station/date/units/timestamp или повреждённое сообщение.

---

# 10. Forecast не является observed fact

Если:

```text
FORECAST Tmax = 30°C
OBSERVED = 33°C
```

то:

```text
REACHED = 33°C
FORECAST_STATUS = BEHIND_OBSERVATION
```

Forecast не может отменить reached.

Forecast используется только для оценки будущего.

---

# 11. HEATING STATE

Минимальные состояния:

```text
HEATING_NOT_CONFIRMED
HEATING_CONFIRMED
COOLING
REHEAT_POSSIBLE
HEATING_ENDED
```

---

# 12. HEATING_CONFIRMED

Определяется только фактическим движением.

Учитывать:

- последовательность observations;
- new local-day highs;
- скорость;
- acceleration/deceleration;
- source freshness;
- source state;
- City Passport timing.

Само наступление типичного времени прогрева не является подтверждением.

Forecast также не является подтверждением.

---

# 13. REACHED

`REACHED` — максимальная фактически доказанная корзина/температура station-day.

Пример:

```text
30 → 32 → 33
```

получаем:

```text
REACHED = 33
```

Reached является монотонным внутри station-day:

```text
33 → 34 → 35
```

Forecast не может вернуть reached назад.

---

# 14. Atomic Reached Event

Каждый новый reached создаёт immutable event:

```text
reached_event_id
station
market_date
temperature
bucket
observed_at
received_at
source_state
source_evidence
previous_reached
generation_id
```

Ни один reached event не должен исчезать.

---

# 15. Главная прогнозная задача V2

Transition Model НЕ прогнозирует:

> финальный Tmax.

Она прогнозирует:

> вероятность достижения следующей market bucket после текущего reached до окончания релевантного дневного температурного цикла.

Например:

```text
REACHED = 33°C

TARGET = 34°C

P(next) = P(33 → 34)
```

---

# 16. Transition Dataset

Агент должен построить causal dataset из доступной истории.

Для каждого исторического reached event создать строку состояния **на момент, когда reached стал известен системе**.

Features минимум:

```text
station
city
date
season

reached
target_next

local_time
time_to_peak
position_in_peak_window

recent_temperature_sequence
heating_velocity
heating_acceleration
time_since_last_high
number_of_recent_highs

cloud
precipitation
wind

forecast_tmax
forecast_range
forecast_age
forecast_minus_observed
model_disagreement

source_state
source_latency
source_freshness

city_passport_features

historical_plateau_context
historical_reheat_context
historical_reversal_context
```

Target:

```text
NEXT_REACHED = YES / NO
```

---

# 17. Causal Integrity Dataset

Запрещено использовать информацию, которая стала известна после decision timestamp.

Для каждой feature доказать:

```text
KNOWN_AT_DECISION_TIME = TRUE
```

Поздняя strict history может использоваться как label/verification, но не как feature исторического решения, если тогда она ещё не была известна.

Особенно закрепить regression case Wellington:

`KNOWN_AT_TIME ≠ KNOWN_LATER`

---

# 18. Transition Probability

Transition Model выдаёт:

```text
transition_probability
transition_class
model_version
feature_generation_id
evidence_grade
```

Например:

```text
P(33 → 34) = 0.58
```

---

# 19. Calibration

Не считать raw model score автоматически честной вероятностью.

Проверить calibration:

- predicted probability;
- actual transition frequency;
- buckets вероятностей;
- sample size;
- city dependence;
- season dependence.

При необходимости использовать calibration layer.

Сохранять:

```text
RAW_SCORE
CALIBRATED_P_NEXT
```

---

# 20. Не придумывать thresholds

Агент не имеет права произвольно установить:

```text
P(next) > 0.60
edge > 0.10
freshness < 5 min
```

если таких доказанных контрактов нет.

Для нового threshold:

1. найти существующее evidence;
2. провести calibration;
3. показать распределение;
4. предложить threshold;
5. зафиксировать rationale;
6. использовать только forward-only.

---

# 21. Remaining Heat

Remaining Heat является объяснением P(next), а не отдельной магической цифрой.

Минимальные группы:

### TIME

- time_to_peak;
- peak position;
- daylight context.

### MOMENTUM

- velocity;
- acceleration;
- recent highs;
- time since last high.

### WEATHER

- cloud;
- precipitation;
- wind;
- relevant available atmospheric facts.

### FORECAST

- forecast Tmax;
- range;
- model disagreement;
- forecast error versus observed.

### CITY

- historical plateau;
- reheat;
- reversal;
- typical heating behavior.

### SOURCE

- freshness;
- latency;
- ALIGNED / FAST_LEADS;
- evidence quality.

Operator card должна объяснять, почему P(next) высокая или низкая.

---

# 22. Exact-Next

После P(next) weather layer выбирает только следующую market bucket.

Например:

```text
REACHED = 33
EXACT_NEXT = YES34
```

Цена не участвует.

Нельзя выбирать другой градус потому, что:

- дешевле;
- ликвиднее;
- красивее выглядит expected return.

---

# 23. Weather Decision Object

Создать immutable объект:

```text
weather_decision_id
generation_id

station
market_date

reached
exact_next

P_next
continuation_class

observed_at
decision_at

source_state
feature_snapshot
model_version
evidence_grade
```

После этого Weather Brain завершает свою работу.

---

# 24. Execution Brain

Execution получает exact-next.

Он не имеет права менять bucket.

Проверить:

```text
token
best_ask
ask_depth
spread
required_shares
exchange_min_order
polymeteo_min_order
VWAP
fees
expected_slippage
book_timestamp
book_age
```

---

# 25. Размер позиции

Базовый paper budget:

`$1`

Сохраняется существующий адаптивный minimum-share контракт, если он уже доказан.

Разделять:

```text
exchange_min_order
polymeteo_min_shares
```

Required size должен удовлетворять обоим.

Не считать 5 shares универсальным правилом биржи.

---

# 26. VWAP

Не использовать best ask как цену всей позиции.

Рассчитать стоимость прохождения необходимой глубины.

Сохранять:

```text
best_ask
executable_VWAP
total_cost
shares
depth_consumed
```

---

# 27. Execution states

Минимум:

```text
EXECUTABLE
WAITING_EXECUTION
EXECUTION_REJECTED
```

Reason codes:

```text
NO_ASK
INSUFFICIENT_DEPTH
MIN_SIZE_NOT_MET
STALE_BOOK
EXCESSIVE_SLIPPAGE
BOOK_UNAVAILABLE
```

---

# 28. WAITING_EXECUTION

Если exact-next = YES34, но купить её сейчас нельзя:

```text
WAITING_EXECUTION
```

Нельзя автоматически перейти на:

- YES33;
- YES35;
- NO34.

Продолжать обновлять execution только пока weather decision остаётся актуальным.

---

# 29. Candidate Expiration

Weather candidate должен иметь lifecycle.

Причины expiration минимум:

```text
NEW_REACHED
HEATING_ENDED
SOURCE_INVALIDATED
MARKET_CLOSED
SETTLEMENT_STARTED
WEATHER_GENERATION_SUPERSEDED
```

При новом reached старый exact-next кандидат закрывается.

---

# 30. Causal Book

Order book должен быть доступен причинно после/около weather decision.

Сохранять:

```text
book_id
captured_at
weather_decision_id
generation_id
```

Запрещено использовать будущий book для более раннего paper fill.

---

# 31. Value Brain

После EXECUTABLE:

```text
fair_probability = calibrated P(next)
market_price = executable VWAP
```

Базовая структура:

```text
raw_edge =
fair_probability - executable_price
```

Затем учитывать известные расходы.

Сохранять:

```text
fair_probability
best_ask
VWAP
fees
slippage
net_edge
```

---

# 32. Value States

Минимум:

```text
VALUE_PASS
VALUE_WAIT
REJECTED_PRICE_NO_EDGE
```

Разделять:

```text
не можем купить
```

и:

```text
можем купить, но цена плохая
```

---

# 33. Weather Edge

Определение:

```text
WEATHER_EDGE =
наша доказанная calibrated probability
следующего перехода
```

Это не прибыль.

---

# 34. Price Edge

Определение:

```text
PRICE_EDGE =
fair_probability
-
executable market price
-
costs
```

Положительный Weather Edge не гарантирует Price Edge.

---

# 35. Market Repricing Lag

Добавить отдельный аналитический слой.

Для каждого reached event сохранять рыночную реакцию:

```text
price_at_reached
price_+1m
price_+5m
price_+10m
price_+20m
price_+30m
...
```

Только при наличии причинно сохранённых books.

Не восстанавливать отсутствующие книги задним числом.

---

# 36. Repricing Event

Определить измеримый market repricing event.

Не придумывать threshold без calibration.

Цель:

измерить время между:

```text
NEW WEATHER FACT
```

и:

```text
MATERIAL MARKET REPRICE
```

---

# 37. Latency Edge

Latency Edge существует только если доказано, что:

1. Polymeteo получил новый погодный факт.
2. Transition Model успел его обработать.
3. Market ещё не полностью переоценил exact-next.
4. Существовал executable book.

Сохранять:

```text
weather_received_at
decision_at
book_at
market_reprice_at
decision_to_reprice_seconds
```

---

# 38. Expected Reprice Window

После накопления достаточного evidence можно построить:

```text
EXPECTED_REPRICE_WINDOW
```

по:

- station;
- city;
- source state;
- transition type;
- time of day;
- market liquidity.

До достаточного evidence:

```text
NO_EVIDENCE
```

Не придумывать lag.

---

# 39. Три типа edge

Для каждого candidate отображать отдельно:

```text
WEATHER EDGE
LATENCY EDGE
PRICE EDGE
```

Не объединять их в непрозрачный score на первом этапе.

---

# 40. ENTRY

Paper entry разрешён только при:

```text
SOURCE              PASS
HEATING             CONFIRMED
REACHED             PROVEN
P_NEXT              VALID
EXACT_NEXT          SELECTED
EXECUTION           EXECUTABLE
VALUE               PASS
OWNER               FREE
CAUSAL INTEGRITY    PROVEN
```

Только тогда:

```text
PAPER_ENTRY
```

---

# 41. Atomic Entry Receipt

В момент entry сохранить атомарно:

```text
position_id
station
market_date

weather_decision_id
generation_id

reached
exact_next
P_next

source_state

book_id
best_ask
VWAP
shares
cost
fees

net_edge

opened_at

owner_id
strategy = TRANSITION_TRADING_V2
```

---

# 42. Один economic owner

На station-day максимум один канонический economic owner.

Shadow/lab стратегии не создают параллельную экономическую прибыль.

---

# 43. Новый reached после открытия позиции

Если после `PAPER_ENTRY` settlement-станция достигает нового доказанного максимума, текущая позиция не закрывается и не заменяется автоматически.

Пример:

```text
ACTIVE POSITION:
REACHED 33 → YES34

NEW OBSERVATION:
34°C

NEW REACHED:
34°C
```

Новый reached создаёт новое поколение решения:

```text
generation N:
33 → 34

generation N+1:
34 → 35
```

Для нового поколения полностью пересчитать:

```text
SOURCE STATE
HEATING STATE
TRANSITION FEATURES
P(34 → 35)
EXACT-NEXT
EXECUTION
VALUE
```

Только после этого допускается рассмотрение replacement.

---

# 44. Старый reached не удаляется

История переходов должна быть immutable.

Например:

```text
30
↓
32
↓
33
↓
34
```

Система должна сохранить отдельные reached events:

```text
REACHED_30
REACHED_32
REACHED_33
REACHED_34
```

и точное время, когда каждый из них:

- наблюдался;
- стал известен Polymeteo;
- был обработан;
- создал или не создал transition candidate.

Нельзя переписывать предыдущий reached новым значением так, чтобы исчезала causal history.

---

# 45. Replacement V2

Replacement — это не вторая позиция.

Это передача единственного economic owner от старой позиции новой.

Пример:

```text
OLD:
YES34

NEW WEATHER STATE:
REACHED = 34
P(34→35) = valid

NEW TARGET:
YES35
```

Для replacement необходимо доказать одновременно:

```text
новая погодная гипотеза
+
новый exact-next
+
исполняемый выход OLD
+
исполняемый вход NEW
+
VALUE_PASS для NEW
+
causal integrity
```

---

# 46. Replacement economics

Перед заменой рассчитать:

```text
OLD:
current bid
exit depth
exit VWAP
exit fees
exit slippage

NEW:
current ask
entry depth
entry VWAP
entry fees
entry slippage

TOTAL:
replacement_cost
realized_old_result
new capital required
new expected edge
```

Нельзя считать replacement бесплатным.

---

# 47. Replacement states

Минимальные состояния:

```text
KEEP
REPLACE
WAITING_REPLACEMENT
REPLACEMENT_REJECTED
REPLACEMENT_EXPIRED
```

Каждое состояние должно иметь `reason_code`.

---

# 48. KEEP

`KEEP` означает:

текущая позиция остаётся economic owner.

Причины могут включать:

```text
NEW_TRANSITION_NOT_STRONG_ENOUGH
NEW_VALUE_NOT_SUFFICIENT
REPLACEMENT_COST_TOO_HIGH
CURRENT_POSITION_STILL_PREFERRED
```

Reason code должен отражать фактическую причину.

Не придумывать эти пороги без calibration.

---

# 49. REPLACE

`REPLACE` разрешён только если:

```text
NEW P(next)       PASS
NEW EXACT-NEXT    VALID
OLD EXIT          EXECUTABLE
NEW ENTRY         EXECUTABLE
NEW VALUE         PASS
OWNER TRANSFER    ATOMIC
```

Операция должна выглядеть причинно:

```text
OLD OWNER
   ↓
EXECUTABLE EXIT
   ↓
REALIZED OLD PAPER RESULT
   ↓
OWNER TRANSFER
   ↓
NEW PAPER ENTRY
   ↓
NEW OWNER
```

Нельзя сначала открыть новую позицию, а потом пытаться закрыть старую.

---

# 50. WAITING_REPLACEMENT

Если новая корзина обоснована, но replacement сейчас невозможно исполнить:

```text
WAITING_REPLACEMENT
```

Например:

```text
NO_OLD_BID
INSUFFICIENT_OLD_EXIT_DEPTH
NO_NEW_ASK
INSUFFICIENT_NEW_ENTRY_DEPTH
STALE_EXIT_BOOK
STALE_ENTRY_BOOK
```

Сигнал не исчезает.

Система продолжает проверять replacement, пока он:

- не станет исполнимым;
- не потеряет погодную актуальность;
- не будет superseded новым reached;
- не закончится heating lifecycle.

---

# 51. REPLACEMENT_REJECTED

Replacement отклоняется, если доказано, что он больше не имеет экономического или погодного смысла.

Например:

```text
NEW_VALUE_NO_EDGE
HEATING_ENDED
TRANSITION_PROBABILITY_DROPPED
REPLACEMENT_COST_EXCEEDS_EDGE
SOURCE_INVALIDATED
```

Сохранять причину и generation.

---

# 52. REPLACEMENT_EXPIRED

Replacement candidate должен истекать при:

```text
NEW_REACHED
HEATING_ENDED
MARKET_CLOSED
SETTLEMENT_STARTED
SOURCE_GENERATION_SUPERSEDED
```

Старый candidate не должен внезапно исполниться после изменения погодной гипотезы.

---

# 53. Replacement и TP

Replacement и TP могут конкурировать за текущую позицию.

Должна существовать одна каноническая arbitration logic.

Нельзя одновременно:

```text
закрыть OLD по TP
```

и:

```text
использовать ту же OLD position для REPLACE
```

Первое причинно исполнившееся экономическое действие получает право изменить owner.

Второе получает:

```text
SUPERSEDED_BY_EXECUTED_ACTION
```

---

# 54. Active Position Lifecycle

Для каждой позиции хранить минимум:

```text
position_id
owner_id
station
market_date
strategy

opened_at
entry_generation_id
entry_weather_decision_id

entry_reached
entry_target
entry_P_next

entry_VWAP
shares
cost
fees

current_status
current_mark

replacement_status
TP_status
settlement_status
```

---

# 55. Open mark

Open mark — только текущая оценка открытой позиции.

Он не является прибылью.

Использовать:

```text
real executable bid
sufficient depth
exit VWAP
```

Если честного executable exit нет:

```text
OPEN_MARK = NO_EXECUTABLE_MARK
```

Не использовать chart price как реализуемую стоимость.

---

# 56. TP lifecycle

Существующий доказанный TP-контракт переиспользовать, если он совместим с V2.

TP может включать существующие уровни:

```text
TP25
TP50
TP90
```

Не менять их без отдельного доказательства необходимости.

Для каждого TP требуется:

```text
real bid
sufficient exit depth
exit VWAP
fees
slippage
timestamp
causal book
```

---

# 57. TP не определяется графиком

Если график показал +50%, но исполнимого bid не было:

TP не считается произошедшим.

Разделять:

```text
CHART_TOUCHED_TP
```

и:

```text
EXECUTABLE_TP
```

Только второе создаёт realized paper result.

---

# 58. Partial exit

Если существующий TP-контракт допускает частичный выход, сохранить его существующую семантику.

Для каждой части:

```text
shares_before
shares_sold
shares_remaining
exit_VWAP
realized_PnL
fees
timestamp
```

Не считать оставшуюся открытую часть реализованной.

---

# 59. Official Settlement

Если позиция остаётся открытой:

```text
→ OFFICIAL_SETTLEMENT_WAIT
```

После официального результата сохранить:

```text
official_source
official_winning_bucket
settled_at
position_result
official_PnL
```

Official result не заменяет историю paper TP.

---

# 60. Финансовые линии

Обязательно раздельно:

```text
OPEN_MARK
REALIZED_PAPER_TP
REALIZED_REPLACEMENT_EXIT
OFFICIAL_SETTLEMENT
SHADOW_RESULT
```

И отдельно по cohort:

```text
LEGACY
TRANSITION_TRADING_V2
```

---

# 61. Нельзя складывать overlapping strategies

Если несколько shadow/lab стратегий анализировали один station-day:

их hypothetical PnL нельзя складывать как несколько независимых сделок.

Экономически существует только канонический owner.

---

# 62. NO — отдельная фаза

NO не должен быть зеркальным конкурентом YES во время активного heating.

Пока состояние:

```text
HEATING_CONFIRMED
```

или:

```text
REHEAT_POSSIBLE
```

приоритет:

```text
reached
→ P(next)
→ exact-next YES
```

---

# 63. Что не является сигналом NO

Запрещено создавать NO только потому, что:

```text
температура стоит
один observation ниже
forecast ниже observed
YES подорожала
прошло обычное время peak
```

Ни один из этих факторов отдельно не доказывает окончание heating.

---

# 64. HEATING_ENDED

Для перехода к late-NO logic требуется доказательство окончания основного прогрева.

Учитывать:

```text
position relative to peak window
несколько последовательных observations
sustained cooling
time since last new high
cloud/wind/precipitation
historical reheat behavior
current reheat probability
source freshness
source agreement
```

Не вводить произвольный универсальный cooling threshold без evidence.

---

# 65. Reheat Risk

Перед NO обязательно рассчитать:

```text
P(REHEAT)
```

или существующий доказанный эквивалент.

Особенно учитывать города, где исторически встречаются:

```text
heat
→ plateau
→ cooling
→ reheating
→ new high
```

---

# 66. Late NO candidate

NO может появиться только после:

```text
HEATING_ENDED = PROVEN
REHEAT_RISK = ACCEPTABLE
SOURCE = VALID
```

Затем NO проходит тот же экономический путь:

```text
TARGET
→ EXECUTION
→ VALUE
→ OWNER
```

NO не получает обходных правил.

---

# 67. Market Repricing Research

Для каждого causal reached сохранять реакцию exact-next рынка.

Минимум:

```text
t0 = reached_known_at

book_t0
book_+1m
book_+5m
book_+10m
book_+20m
book_+30m
book_+60m
```

Только реально сохранённые books.

---

# 68. Repricing metrics

После достаточного объёма данных определить и документировать:

```text
initial_executable_price
max_favorable_price
time_to_material_reprice
time_to_25pct_reprice
time_to_50pct_reprice
favorable_window_duration
```

Конкретные определения `material/25/50` должны быть формализованы до использования.

---

# 69. Station-to-market lag

Измерять отдельно по station/city:

```text
WEATHER FACT KNOWN
        ↓
MARKET STARTS REPRICE
        ↓
MARKET MATERIAL REPRICE
```

Сохранять распределение, а не одну среднюю цифру.

Минимально:

```text
median
p25
p75
sample_count
evidence_grade
```

---

# 70. Latency Edge не является обязательным gate V1

На первом этапе `LATENCY_EDGE` должен быть измеряемым доказательством, но не обязательно блокирующим gate.

Не вводить:

```text
NO LATENCY EDGE → NO TRADE
```

без отдельной calibration.

Главные экономические gates V2:

```text
WEATHER
EXECUTION
VALUE
```

Latency сначала измеряется.

---

# 71. P(next) performance

Transition Model оценивать не только accuracy.

Обязательно:

```text
Brier Score
calibration
predicted vs observed
sample count
base rate
```

Дополнительно по возможности:

```text
log loss
ROC/AUC
precision by probability band
```

Но торговое решение нельзя оптимизировать только под AUC.

---

# 72. Walk-forward validation

Запрещён random split, который смешивает будущие station-days с прошлым.

Использовать:

```text
TRAIN:
past

VALIDATE:
future
```

Например rolling/walk-forward windows.

Цель — максимально приблизить проверку к реальной forward эксплуатации.

---

# 73. Разрезы calibration

Проверять минимум:

```text
overall
by city
by climate regime
by season
by time-to-peak band
by source state
by reached transition
```

Если sample мал:

```text
NO_EVIDENCE
```

а не ложная точность.

---

# 74. Control Cases

Обязательные regression cases должны включать минимум:

### Busan 2026-08-21

Доказать:

```text
33°C = reached
forecast ~30 не отменяет reached
YES34 = exact-next
FAST observation причинно известен
```

Историческое окно YES34 использовать только как regression/evidence, не как новый PnL.

### Wellington 2026-08-21

Доказать:

```text
FAST не видел позднее найденный краткий пик
KNOWN_AT_TIME != KNOWN_LATER
```

Нельзя создать hindsight entry.

---

# 75. Дополнительные control cases

Использовать существующий реестр случаев для поиска минимум:

```text
successful next transition
failed next transition
plateau
reheat
late cooling
source conflict
FAST_LEADS
illiquid market
replacement possible
replacement impossible
```

---

# 76. Candidate Journal

Каждый candidate должен попасть в immutable journal.

Минимально:

```text
candidate_id
generation_id
station
date

reached
exact_next
P_next

weather_status
execution_status
value_status
owner_status

final_status
reason_code
timestamps
```

---

# 77. Candidate final statuses

Каждый candidate обязан закончиться одним из состояний:

```text
ENTRY
WAITING_EXECUTION
REJECTED_WEATHER
REJECTED_SOURCE
REJECTED_PRICE_NO_EDGE
EXPIRED_NEW_REACHED
EXPIRED_HEATING_ENDED
EXPIRED_MARKET_CLOSED
SUPERSEDED
```

Не должно быть исчезнувших кандидатов.

---

# 78. Operator Card

Одна карточка на station-day.

Минимальный пример:

```text
CITY:
Busan

STATION:
RKPK

DATE:
2026-08-21

STATE:
HEATING_CONFIRMED

SOURCE:
FAST_LEADS
EVIDENCE:
PROVEN

TEMPERATURE:
30 → 32 → 33°C

REACHED:
33°C

PEAK WINDOW:
13:00–15:00

TIME TO PEAK:
3h 04m

MOMENTUM:
POSITIVE

P(next):
P(33→34) = 0.58

MODEL:
transition_vX
CALIBRATION:
VALID

TARGET:
YES34

EXECUTION:
ASK 0.18
VWAP 0.19
DEPTH PASS

VALUE:
FAIR 0.58
EXECUTABLE 0.19
NET EDGE <calculated>

LATENCY:
MEASURED / NO_EVIDENCE

OWNER:
FREE

DECISION:
ENTRY

REASON:
WEATHER_EXECUTION_VALUE_PASS
```

---

# 79. Operator Card после позиции

После ENTRY показывать отдельно:

```text
POSITION
entry
shares
cost

OPEN MARK
real executable mark

REALIZED PAPER TP
separate

REPLACEMENT
state

OFFICIAL
pending / settled
```

Никакой общей «profit» цифры, смешивающей эти линии.

---

# 80. System health

Создать health summary V2:

```text
station_days_seen
heating_confirmed
reached_events
transition_candidates

source_conflicts
FAST_LEADS

execution_pass
execution_wait

value_pass
value_reject

entries
replacements
TPs
official_closes

expired_candidates
silent_candidate_loss
```

Критически:

```text
silent_candidate_loss = 0
```

---

# 81. Latency observability

Измерять:

```text
source_observed → source_received
source_received → reached_created
reached_created → P_next
P_next → exact_next
exact_next → book
book → execution
execution → value
value → paper_entry
```

Это позволит понять, где система сама съедает свой market edge.

---

# 82. Latency budget

Не придумывать максимальные latency thresholds без baseline.

Сначала измерить распределения.

После накопления evidence можно отдельно установить SLO.

---

# 83. Fail closed

При невозможности доказать любой критический элемент economic path система должна переходить в безопасное состояние и **не создавать новую paper position**.

Критические элементы:

```text
settlement station identity
market date
units
source freshness
reached evidence
P(next) generation
exact-next identity
token identity
order book
execution feasibility
value decision
owner state
causal generation
```

Если один из них не доказан:

```text
ENTRY = BLOCKED
```

с конкретным `reason_code`.

Нельзя заменять отсутствие доказательства предположением.

---

# 84. NO_EVIDENCE не равно FALSE

Критическое правило:

```text
NO_EVIDENCE != FALSE
NO_EVIDENCE != TRUE
```

Например, отсутствие доказанного station→market lag не означает:

```text
LATENCY_EDGE = FALSE
```

Правильный результат:

```text
LATENCY_EDGE = NO_EVIDENCE
```

Так же обрабатывать:

- elevation;
- historical reheat;
- source latency baseline;
- transition probability для редкой корзины;
- market repricing lag;
- calibration под конкретный город.

---

# 85. Reason Codes

Reason codes должны быть стабильными и пригодными для последующего анализа.

Минимальные семейства:

```text
SOURCE_*
HEATING_*
REACHED_*
TRANSITION_*
EXECUTION_*
VALUE_*
OWNER_*
REPLACEMENT_*
TP_*
SETTLEMENT_*
CAUSAL_*
MARKET_*
SYSTEM_*
```

Не использовать свободный текст как единственный источник причины.

Можно хранить:

```text
reason_code
reason_detail
```

---

# 86. Один финальный verdict на generation

Каждая decision generation должна иметь один канонический итог.

Например:

```text
generation_1042

FINAL:
WAITING_EXECUTION
```

или:

```text
FINAL:
ENTRY
```

Нельзя, чтобы разные подсистемы одновременно считали одно поколение:

```text
ENTRY
REJECTED
WAITING
```

без явной причинной последовательности.

---

# 87. Generation supersession

Новое поколение должно явно supersede старое.

Пример:

```text
generation 10:
REACHED 33 → YES34

generation 11:
REACHED 34 → YES35
```

Тогда:

```text
generation 10
status = SUPERSEDED_BY_GENERATION_11
```

Не удалять generation 10.

---

# 88. Idempotency

Повторный запуск одного и того же обработчика на одинаковом input generation не должен:

- создавать вторую позицию;
- создавать второго owner;
- удваивать PnL;
- повторно исполнять TP;
- повторно выполнять replacement.

Каждая экономическая операция должна иметь стабильный idempotency key.

Минимально включать:

```text
station
market_date
generation_id
action_type
strategy
```

---

# 89. Atomic owner mutation

Создание, передача или освобождение owner должно происходить атомарно.

Запрещена ситуация:

```text
OLD OWNER still active
+
NEW OWNER already active
```

для одного station-day.

После любой операции invariant:

```text
economic_owner_count <= 1
```

---

# 90. Crash recovery

Если процесс падает между:

```text
decision
→ paper execution
→ owner mutation
```

после рестарта система должна понять:

- было ли действие фактически записано;
- есть ли owner;
- есть ли position;
- можно ли безопасно продолжить.

Не создавать новую позицию только потому, что отсутствует последний UI snapshot.

Источник истины должен быть журнал/ledger, а не только `latest.json`.

---

# 91. Immutable Economic Ledger

Все экономические действия V2 записывать в append-only ledger.

Минимальные event types:

```text
CANDIDATE_CREATED
ENTRY_EXECUTED
ENTRY_REJECTED
POSITION_MARKED
TP_EXECUTED
REPLACEMENT_PROPOSED
REPLACEMENT_EXECUTED
REPLACEMENT_REJECTED
POSITION_CLOSED
OFFICIAL_SETTLED
OWNER_ASSIGNED
OWNER_RELEASED
```

Каждый event:

```text
event_id
timestamp
station
market_date
strategy
generation_id
position_id
owner_id
action
inputs
result
reason_code
```

---

# 92. Latest state не является единственным доказательством

`latest.json` разрешено использовать для удобства оператора.

Но восстановление истории должно быть возможно из:

```text
append-only journal / ledger
```

Нельзя считать исчезновение записи из `latest.json` доказательством, что события не было.

---

# 93. Model Versioning

Каждая P(next) должна ссылаться на:

```text
model_name
model_version
feature_schema_version
calibration_version
training_cutoff
```

Если модель обновилась внутри дня, старые решения не пересчитывать задним числом.

Новое решение использует новую generation.

---

# 94. Training cutoff

Для любой модели необходимо доказать:

```text
training_data_max_timestamp < forward_decision_timestamp
```

Нельзя обучить модель на будущем дне и затем считать ранние решения этого дня forward proof.

---

# 95. Feature schema freeze

Перед forward activation зафиксировать feature schema.

После activation:

- новые feature можно записывать read-only;
- нельзя молча менять смысл существующих feature;
- любое изменение decision semantics требует новой model/version boundary.

---

# 96. Calibration freeze

Calibration layer также versioned.

После activation конкретной cohort:

```text
calibration_version = frozen
```

Нельзя задним числом менять probabilities уже созданных positions.

---

# 97. Data leakage tests

Добавить автоматические тесты против hindsight leakage.

Минимально проверять:

```text
feature.observed_at <= decision_at
feature.known_at <= decision_at
book.captured_at <= economic_action_at
model.training_cutoff < activation boundary
```

Поздние labels допускаются только как labels.

---

# 98. Timezone correctness

Для каждого station-day использовать локальный календарный день рынка.

Хранить одновременно:

```text
UTC timestamp
local timestamp
market_date
timezone
```

Особенно тестировать переход через:

```text
00:00 local
DST changes
UTC date != local date
```

---

# 99. Units correctness

Все расчёты должны явно знать:

```text
native_units
normalized_units
market_bucket_units
```

Запрещено молча сравнивать °C и °F.

Conversion должен иметь тесты на границах bucket.

---

# 100. Bucket boundary correctness

Exact-next определяется правилами конкретного market.

Не предполагать, что всегда:

```text
33 → 34
```

Некоторые рынки могут иметь:

```text
≤X
exact X
range X-Y
≥X
```

Exact-next resolver обязан использовать фактический bucket contract.

---

# 101. Terminal bucket

Если reached уже находится в верхней terminal bucket:

```text
≥36
```

не создавать несуществующую:

```text
YES37
```

Система должна получить специальный verdict:

```text
NO_HIGHER_EXACT_NEXT_BUCKET
```

и перейти к соответствующей lifecycle logic.

---

# 102. Lower/Range buckets

Если рынок использует диапазоны, transition logic должна оперировать bucket boundary, а не только integer degree.

Например:

```text
current reached belongs to 30–31
next valid bucket = 32–33
```

Правило должно следовать market contract, не универсальной арифметике.

---

# 103. Market identity freeze

После выбора exact-next сохранить:

```text
market_id
condition_id
token_id
side
bucket_label
bucket_bounds
```

Execution обязан работать именно по этой identity.

Не разрешать автоматическую подмену token при refresh market catalog без новой validation.

---

# 104. Market closed / paused

Если market:

```text
closed
paused
resolved
not accepting orders
```

результат:

```text
EXECUTION_REJECTED
reason = MARKET_NOT_TRADABLE
```

Не ждать бесконечно `WAITING_EXECUTION`.

---

# 105. Book freshness

Book freshness должна измеряться.

Если threshold уже существует и доказан — переиспользовать.

Если нет:

- сначала собирать `book_age`;
- исследовать distribution;
- не придумывать arbitrary freshness gate.

До определения threshold можно fail closed только при явно отсутствующем/невалидном book.

---

# 106. Spread observability

Spread обязательно записывать:

```text
best_bid
best_ask
spread_abs
spread_pct
```

Spread сам по себе не меняет exact-next.

Он может участвовать в execution/value economics.

---

# 107. Slippage

Разделять:

```text
observed_book_VWAP
expected_slippage
realized_paper_slippage
```

Если paper simulation использует book walking, записывать точную модель fill.

Не выдавать hypothetical mid-price за executable fill.

---

# 108. Fees

Fee model должен иметь version.

Сохранять:

```text
fee_model_version
estimated_fees
```

Если Polymarket меняет fee regime, новые решения используют новую version с отдельной effective boundary.

Старые результаты не пересчитывать молча.

---

# 109. Budgeting

Размер позиции определяется после:

```text
weather
execution
value
```

а не до выбора target.

Базовый paper budget:

```text
$1
```

если это текущий контракт.

Adaptive minimum допускается только в рамках уже установленного ограничения.

---

# 110. Budget cap

Должен существовать жёсткий максимальный paper budget на одну economic action.

Если существующий cap уже определён — переиспользовать.

Если нет — не придумывать новый production-risk контракт внутри этой задачи; оставаться в текущем бумажном sizing режиме.

---

# 111. No price chasing

Если candidate прошёл Weather, но цена ухудшается:

система может пересчитывать Value.

Но нельзя повышать допустимую цену только потому, что рынок убегает.

Каждая новая цена должна снова пройти:

```text
VALUE_CHECK
```

---

# 112. No FOMO fallback

Запрещён fallback:

```text
YES34 became expensive
→ buy YES35 because cheaper
```

или:

```text
YES34 unavailable
→ buy NO34
```

Target меняется только новой weather generation.

---

# 113. Transition probability invalidation

P(next) должна быть пересчитана при существенном новом погодном evidence.

Минимально:

```text
new reached
new source conflict
heating ended
material cooling sequence
new precipitation regime
new generation of required inputs
```

Не продолжать использовать старую P(next) после изменения основания.

---

# 114. P(next) expiry

Probability object должен иметь lifecycle.

Он истекает при:

```text
GENERATION_SUPERSEDED
NEW_REACHED
HEATING_ENDED
SOURCE_INVALIDATED
MARKET_DAY_ENDED
```

---

# 115. Transition classes — только объяснение

Если используются:

```text
WEAK
MEDIUM
STRONG
```

они должны быть derived from calibrated probability bands.

Не использовать отдельную непрозрачную классификацию, противоречащую P(next).

---

# 116. Probability uncertainty

Где возможно, сохранять uncertainty.

Например:

```text
P_next = 0.58
confidence/evidence = PARTIAL
sample_support = 42
```

Не выдавать одинаковую уверенность для:

```text
5000 examples
```

и:

```text
5 examples
```

---

# 117. Sparse city fallback

Если для конкретного города недостаточно данных:

не обучать фальшиво точную city-specific модель.

Разрешён fallback на:

```text
climate-regime model
global model
```

только если он валидирован.

Карточка должна показывать:

```text
MODEL_SCOPE = GLOBAL / REGIME / CITY
```

---

# 118. Model hierarchy

Рекомендуемая логика:

```text
CITY model
если доказан и sample достаточен
        ↓ иначе
CLIMATE/REGIME model
        ↓ иначе
GLOBAL model
```

Порог достаточности sample не придумывать без исследования.

---

# 119. Baseline model

Перед сложной моделью обязательно построить простой baseline.

Например:

```text
historical reached-next frequency
conditioned by time-to-peak
```

Новая модель должна сравниваться с baseline.

Если сложная модель не превосходит baseline устойчиво — не считать её улучшением.

---

# 120. Ablation / feature importance

Для понимания Transition Model провести анализ, насколько реально помогают:

```text
time_to_peak
momentum
forecast error
cloud
wind
source state
city passport
```

Не обязательно использовать feature importance как торговый gate.

Цель — понять, модель не учит ли случайные корреляции.

---

# 121. Robustness against forecast failure

Отдельно оценить дни, когда:

```text
forecast materially below observed
```

и:

```text
forecast materially above observed
```

Проверить, умеет ли Transition Model переключаться на фактическую погоду.

---

# 122. FAST_LEADS performance

Отдельно оценивать Transition Model для:

```text
SOURCE_STATE = FAST_LEADS
```

Нужно понять:

- точность fast new highs;
- false jump rate;
- transition success rate;
- market repricing lag после FAST_LEADS.

Это потенциально наиболее ценный режим.

---

# 123. Source conflict recovery

После `CONFLICT` система должна уметь восстановиться.

Когда конфликт разрешён:

```text
CONFLICT
→ RESOLVED
→ new generation
```

Нельзя продолжать старую блокированную generation без нового evidence snapshot.

---

# 124. False fast spike

Если FAST дал новый high, а затем доказано, что observation был invalid:

- reached нельзя просто молча удалить;
- создать correction event;
- invalidation generation;
- активный candidate/position обрабатывается согласно correction policy.

Не придумывать PnL correction задним числом без экономического основания.

---

# 125. Observation correction journal

Любая correction должна содержать:

```text
original_event_id
corrected_event_id
reason
known_at
evidence
affected_generations
```

---

# 126. Position after source invalidation

Если source invalidation происходит после paper entry:

не удалять position из истории.

Создать событие:

```text
SOURCE_EVIDENCE_INVALIDATED_AFTER_ENTRY
```

и передать ситуацию в lifecycle/risk rules бумажной стратегии.

Решение должно быть видимым.

---

# 127. No historical fantasy fills

Для control cases нельзя писать:

```text
мы бы купили по 18¢
```

если нет доказанного executable causal book.

Разделять:

```text
CHART OPPORTUNITY
BOOK OPPORTUNITY
EXECUTABLE PAPER OPPORTUNITY
```

---

# 128. Opportunity taxonomy

Каждый missed case классифицировать минимум как:

```text
WEATHER_MISSED
SOURCE_MISSED
DECISION_MISSED
EXECUTION_MISSED
VALUE_REJECTED
OWNER_BLOCKED
REPLACEMENT_FAILED
MARKET_ALREADY_REPRICED
```

Это поможет не чинить погодную модель, если сломалась доставка решения.

---

# 129. Missed opportunity не является PnL

Если позиция не открылась:

```text
realized_PnL = 0 / NONE
```

Не считать hypothetically possible return прибылью.

Сохранять отдельно:

```text
missed_opportunity_analysis
```

---

# 130. Entry timing metrics

Для каждой позиции V2 измерять:

```text
weather_fact_to_entry
reached_to_entry
decision_to_entry
entry_to_market_reprice
entry_to_next_reached
```

Это ключевые показатели новой стратегии.

---

# 131. Outcome metrics

Для каждого transition candidate:

```text
next_reached eventually?
time_to_next_reached
market repriced?
time_to_reprice
entry executed?
TP executed?
official outcome?
```

---

# 132. Economic metrics

По V2 отдельно считать:

```text
entries
wins
losses
realized paper PnL
official PnL
average entry VWAP
average net edge at entry
average slippage
replacement cost
TP capture
```

Не выдавать open mark за realized result.

---

# 133. Calibration vs trading performance

Не оптимизировать Transition Model только на PnL.

Сначала:

```text
probability calibration
```

затем:

```text
economic selection via Value
```

Иначе модель может стать некалиброванной и случайно подстроенной под исторические цены.

---

# 134. Market price cannot be training label for weather

P(next) weather model не должен учиться на будущей рыночной цене как на proxy weather outcome.

Weather label:

```text
NEXT_REACHED YES/NO
```

Market data используется отдельно для Value/Latency research.

---

# 135. Separation of concerns

Подсистемы должны иметь чёткие права:

```text
Weather Brain:
что вероятно произойдёт?

Exact-next resolver:
какой token соответствует следующему переходу?

Execution:
можно ли купить?

Value:
стоит ли покупать?

Owner:
можно ли экономически открыть/заменить?

Lifecycle:
что делать с уже существующей позицией?
```

Ни одна подсистема не должна тайно выполнять работу другой.

---

# 136. Read-only diagnostics

Любые новые аналитические поля можно сначала записывать read-only.

Но после activation экономическое решение должно идти только через канонический V2 path.

Не создавать новую shadow-позицию для каждого диагностического слоя.

---

# 137. Canary 1

Перед activation провести первый canary без экономических действий.

Проверить минимум:

```text
source
heating
reached
P_next
exact_next
book
execution
value
candidate journal
operator card
```

Paper entry должен быть принудительно disabled.

---

# 138. Canary 2

Второй canary должен пройти полный paper decision lifecycle, но без real orders.

Проверить:

```text
owner assignment
paper entry
mark
TP path
replacement path
closeout compatibility
```

---

# 139. Activation prerequisites

До активации доказать:

```text
no silent candidate loss
single owner invariant
no early forecast entries
causal generation intact
execution uses real book
value uses VWAP
P_next versioned
accounting separated
legacy positions preserved
```

---

# 140. Activation

После успешных canary:

создать точную timestamped boundary:

```text
TRANSITION_TRADING_V2_ACTIVATED_AT
```

Все новые eligible station-days после boundary используют V2.

---

# 141. Forward-only proof

После activation запрещено считать исторические control cases результатом V2.

Реальное evidence новой стратегии начинается только после boundary.

---

# 142. Initial forward review

После первых независимых V2 cases собрать review:

```text
source success
heating detection
transition calibration
execution success
value rejects
entries
candidate expiry
replacement
latency
accounting integrity
```

Не менять модель после каждого отдельного результата.

---

# 143. Minimum sample discipline

Не заявлять profitability по:

```text
1
2
3
```

удачным кейсам.

Использовать заранее определённый evidence contract проекта для достаточного количества независимых official closes.

До этого:

```text
PROFITABILITY = NO_EVIDENCE / PARTIAL
```

смотря по существующему контракту.

---

# 144. Model changes after activation

Любое существенное изменение:

```text
P_next model
calibration
value threshold
transition threshold
NO logic
replacement economics
```

должно создавать новую version/boundary.

Нельзя менять действующую cohort молча.

---

# 145. Bug fixes vs model changes

Разделять:

### BUG FIX

Исправляет нарушение уже заявленного контракта.

Например:

```text
wrong timezone conversion
```

### MODEL CHANGE

Меняет торговое решение.

Например:

```text
P_next threshold 0.55 → 0.62
```

Model change требует forward boundary.

---

# 146. Full test suite

Перед deployment:

- targeted tests;
- regression control cases;
- full repository suite;
- `git diff --check`;
- runtime manifest/hash checks.

Не считать PermissionError или environment noise функциональным fail без доказательства, но не игнорировать реальные test failures.

---

# 147. Server deployment

Deployment должен:

1. сделать backup;
2. копировать только нужные файлы;
3. обновить manifests/hashes;
4. daemon-reload, если требуется;
5. не рестартовать unrelated trading/runtime units;
6. запустить bounded canary;
7. проверить failed units;
8. проверить runtime identity/topology.

---

# 148. Post-deploy proof

После deployment подтвердить:

```text
correct runtime code
correct state path
correct activation boundary
early forecast entry disabled
new candidate path working
orders/live/TG/risk still disabled
```

---

# 149. Observability dashboard / report

Сформировать человекочитаемый summary минимум:

```text
V2 station-days
heating confirmed
reached events
P_next generated
exact-next candidates
execution pass/wait/reject
value pass/reject
entries
replacements
TPs
official closes
candidate losses
source conflicts
FAST_LEADS
```

---

# 150. Главные инварианты

Всегда должны быть истинны:

```text
EARLY_FORECAST_VALUE cannot create new V2 economic position

reached comes from observed evidence

forecast cannot undo reached

exact-next chosen without price

execution cannot change bucket

value cannot change bucket

one station-day <= one economic owner

no future book used for past decision

no hindsight features in P(next)

open mark != realized PnL

missed opportunity != PnL

old cohort != V2 cohort
```

---

# 151. Definition of Done

Работа считается завершённой только когда доказано:

1. Ранние forecast entries для новой cohort отключены.
2. Legacy positions не повреждены.
3. Source state корректно различает ALIGNED / FAST_LEADS / STALE / CONFLICT / INVALID.
4. HEATING_CONFIRMED основан на фактах.
5. Каждый новый reached создаёт immutable event.
6. Transition dataset не содержит hindsight leakage.
7. P(next) versioned и calibrated либо честно помечен как ещё не готовый для economic gating.
8. Exact-next определяется только weather + market bucket rules.
9. Execution использует реальный ask/depth/VWAP.
10. Value использует executable price, а не chart/mid.
11. Candidate lifecycle не теряет сигналы молча.
12. Replacement работает причинно и атомарно.
13. NO не обходит активную reached-next logic.
14. TP использует executable bid/VWAP.
15. Official settlement считается отдельно.
16. Accounting старой и новой cohort разделён.
17. Market repricing lag собирается causal образом.
18. Latency Edge не выдумывается при отсутствии evidence.
19. Один station-day не имеет двух economic owners.
20. Full tests зелёные.
21. Runtime identity/topology доказаны после deployment.
22. Live/orders/risk/Telegram остаются выключенными.
23. Два canary пройдены.
24. Установлена точная forward-only activation boundary.
25. Первые результаты V2 не смешиваются с историческими control cases.

---

# 152. Итоговая философия Transition Trading V2

Polymeteo больше не должен спрашивать утром:

> «Какой будет финальный градус?»

Он должен спрашивать последовательно:

```text
Что уже точно произошло?
        ↓
REACHED

Продолжается ли физический прогрев?
        ↓
HEATING / REMAINING HEAT

Какова честная вероятность ещё одного шага?
        ↓
P(next)

Какая ровно следующая корзина соответствует этому шагу?
        ↓
EXACT-NEXT

Можно ли её реально купить?
        ↓
EXECUTION

Дешевле ли рынок нашей честной оценки с учётом расходов?
        ↓
VALUE

Есть ли свободный/заменяемый economic owner?
        ↓
OWNER

Только тогда:
        ↓
PAPER ENTRY
```

Главное преимущество, которое должен искать Polymeteo:

```text
ФИЗИЧЕСКАЯ ПОГОДА УЖЕ ИЗМЕНИЛАСЬ
            ↓
POLYMETEO ЭТО УЖЕ ДОКАЗАЛ
            ↓
P(next) УЖЕ ПЕРЕСЧИТАНА
            ↓
РЫНОК ЕЩЁ НЕ ПОЛНОСТЬЮ ПЕРЕОЦЕНИЛ
            ↓
EXACT-NEXT ЕЩЁ ИСПОЛНИМА ПО ВЫГОДНОЙ ЦЕНЕ
            ↓
ENTRY
```

Это и есть каноническая идея `Polymeteo Transition Trading V2`.

---

# Инструкция агенту перед реализацией

Перед любыми изменениями агент обязан полностью прочитать это ТЗ и актуальные handoff-файлы, затем проверить правильный worktree, branch, HEAD, git status, runtime path, runtime identity и topology. Необходимо сохранить существующий dirty package и создать recoverable snapshot.

До выдачи пользователю краткого понимания стратегии, перечня переиспользуемых и изменяемых компонентов, поэтапного плана, рисков и точной economic activation boundary ничего не менять.

Не придумывать отсутствующие thresholds. Не включать live trading, реальные orders, production risk или влияние Telegram. Не удалять и не переписывать legacy positions и legacy PnL. К реализации приступать только после подтверждения пользователя.

