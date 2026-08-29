# Source Lead Shadow: forensic-аудит `+$307.83`

Дата проверки: 2026-08-27.  Runtime: Server68, Git identity
`13b54e3ce34717c63b8b76a54becde03ea4f8188`.

## Вердикт

`ARTIFACT`.

`+$307.82898` не является доказанной прибылью WU.  Сумма получилась из-за
ошибочного settlement-условия для exact-корзины:

```text
текущий shadow: official_max >= target  -> YES выиграл
правильно:       official winner == exact target bucket
```

В обоих закрытых случаях официальный максимум был `26°C`. Куплены были exact
`YES20` (Мехико) и exact `YES24` (Лондон). Публичный Polymarket API показывает
для обоих этих YES-token outcome `0`, а победителем — exact `26°C`.

Следовательно:

```yaml
SHADOW REPORTED SETTLEMENT PNL: +$307.82898
CORRECT EXACT-TOKEN PAPER PNL:   -$2.09602
OVERSTATEMENT:                  +$309.92500
REALIZED TP PNL:                 $0.00000
STRICT EXECUTABLE PNL:           NOT PROVEN
PROVABLE POSITIVE PROFIT:        $0.00
```

`STRICT EXECUTABLE PNL` оставлен `NOT PROVEN`: причинные книги имеют local
capture time, token, hash и достаточную ask-глубину, но их
`exchange_timestamp` пуст, реальной заявки не было, а все последующие lifecycle
проверки двух позиций закончились без единого `PROVEN`-события. Это не меняет
экономический вывод: даже если принять FAST fills как исполнимые, обе exact
корзины проиграли и дали бы `-$2.09602`, а не прибыль.

Entry fee во всех пересчётах воспроизведён по действующей формуле
`round(shares × 0.05 × VWAP × (1 − VWAP), 5)`. Для проигравшего exact YES
официальная выплата равна нулю, поэтому settlement PnL равен `−total_cost`.

## Граница выборки

Снимок, на котором впервые отображалось `+$307.83`, содержал пять независимых
station-day:

| Station | Город | Дата | Переход | Exact token | Статус на проверке |
|---|---|---:|---:|---|---|
| EGLC | London | 2026-08-26 | `23→24°C` | YES24 | официально resolved, YES24 = 0 |
| MMMX | Mexico City | 2026-08-26 | `19→20°C` | YES20 | официально resolved, YES20 = 0 |
| RPLL | Manila | 2026-08-27 | `30→31°C` | YES31 | unresolved |
| LTAC | Ankara | 2026-08-27 | `28→29°C` | YES29 | unresolved |
| SBGR | Sao Paulo | 2026-08-27 | `22→23°C` | YES23 | unresolved |

К `2026-08-27T16:04:58Z` runtime уже содержал шестой, более поздний кейс CYYZ
Toronto (`t_received=2026-08-27T14:45:23.599405Z`). Он не входил в исходную
пятёрку и не влияет на `+$307.82898`. Текущее состояние: `6 signals / 6
station-days / 2 settled / 4 unresolved / TP 0`.

Дубликатов в текущем state нет: `6 event_id = 6 unique`, `6 token_id = 6
unique`, `6 station-day = 6 unique`.

## Кейс 1 — London, EGLC, `23→24°C`

### Временная линия и identity

| Событие | UTC | Доказательство |
|---|---|---|
| WU observation | `11:01:41` | FAST identity: WU/EGLC/daily_max_temperature/C/2026-08-26 |
| WU впервые получен системой | `11:02:58` | `fast_first_seen_at_utc` |
| FAST_OPEN и causal book | `11:06:38.170272` | exact YES24, hash `5b9a43...c88a61` |
| FULL model decision | `10:11:33` | существовал до WU и FAST_OPEN |
| NOAA/WRH подтвердил 24°C | `11:41:28.080905` | lead `2310.080905 s` (`38m30.081s`) |
| официальный итог | после завершения local-day | `26°C`; exact YES26 = 1, exact YES24 = 0 |

Event-contract: `highest-temperature-in-london-on-august-26-2026`, contract
hash `55005705...aea50`. Правила Polymarket указывают NOAA WRH, London City
Airport, колонку `Temp`, целые °C и URL
`https://www.weather.gov/wrh/timeseries?site=eglc`.

Модельная карточка `ffffe66e...a116` заморожена до FAST: official reached 23,
target 24, exact token
`58499598298917244523655494736904036993608284986130193570896934750826816700350`,
FULL `P(next)=0.9818276454`, generation
`c89d8ec5-58c0-4cbe-8014-4e88be0a00ed`.

### FAST

FAST book: bid/ask `0.06/0.07`, min size `5`, tick `0.01`.

Исполнение минимального gross `$1` по сохранённым ask-levels:

```text
5.000 shares × $0.07 = $0.350
8.125 shares × $0.08 = $0.650
shares                 = 13.125
VWAP                   = $0.0761904762
entry fee              = $0.04619
total cost             = $1.04619
```

После FAST в causal divergence snapshots максимальный ask был `$0.08`, но
максимальный исполнимый bid — только `$0.06`. Обычный TP25 недостижим. В Source
Lead `realized_tp_usd=null`; из `1704` lifecycle rows нет ни одного `PROVEN`
exit/mark (`721 CURRENT_BOOK_CLOCK_INVALID`, `949 fetch failures`, остальные
после закрытия не являются exit proof).

Правильный exact settlement:

```text
YES24 payout = $0
FAST settlement PnL = $0 - $1.04619 = -$1.04619
```

Shadow ошибочно посчитал `26 >= 24`, выплатил `13.125` shares и показал:

```text
13.125 - 1.04619 = +$12.07881   # ARTIFACT
```

### CONTROL

В момент NOAA/WRH confirmation exact YES24 book имел bid/ask `0.03/0.05`, hash
`788b02ee...57feb`. На ask `$0.05` было `78.38` shares, поэтому:

```text
shares      = 20.000
VWAP        = $0.05
gross       = $1.00
entry fee   = $0.04750
total cost  = $1.04750
settlement  = -$1.04750
```

FAST был не дешевле CONTROL:

```text
FAST VWAP - CONTROL VWAP = +$0.0261904762/share
FAST settlement advantage = -1.04619 - (-1.04750) = +$0.00131
```

Последние `$0.00131` — меньшая entry fee из-за иной цены при фиксированном
gross `$1`, а не прибыль и не полезное рыночное опережение.

## Кейс 2 — Mexico City, MMMX, `19→20°C`

### Временная линия и identity

| Событие | UTC | Доказательство |
|---|---|---|
| WU observation | `16:29:19` | FAST identity: WU/MMMX/daily_max_temperature/C/2026-08-26 |
| WU впервые получен системой | `16:33:20` | `fast_first_seen_at_utc` |
| FAST_OPEN и causal book | `16:34:16.429242` | exact YES20, hash `cef7bae4...8e98e` |
| FULL model decision | `16:21:19` | существовал до WU и FAST_OPEN |
| NOAA/WRH подтвердил 20°C | `17:08:36.546280` | lead `2116.546280 s` (`35m16.546s`) |
| официальный итог | после завершения local-day | `26°C`; exact YES26 = 1, exact YES20 = 0 |

Event-contract: `highest-temperature-in-mexico-city-on-august-26-2026`, contract
hash `b2dff6bc...b68672`. Правила указывают NOAA WRH, Benito Juárez Airport,
колонку `Temp`, целые °C и URL
`https://www.weather.gov/wrh/timeseries?site=mmmx`. WU разрешён только как
secondary source при отсутствии NOAA; финальный NOAA result был доступен.

Модельная карточка `1179ba20...627e3` заморожена до FAST: official reached 19,
target 20, exact token
`2183137808691508144342298005013405238306009988389077627844929421720786043036`,
FULL `P(next)=0.9892922164`, generation
`39ac6b64-e3d0-4e9b-b4bc-421e181b75ae`.

### FAST

FAST book: bid отсутствовал, best ask `$0.001`, min size `5`, tick `0.001`.
Причинная ask-глубина для gross `$1`:

```text
121.0 shares × $0.001 = $0.121
175.8 shares × $0.005 = $0.879
shares                  = 296.8
VWAP                    = $0.0033692722
entry fee               = $0.04983
total cost              = $1.04983
```

Во всём causal divergence window best ask оставался `$0.001`, а bid так и не
появился. TP не только не достигнут — в сохранённом окне отсутствует доказуемый
выход. В Source Lead `realized_tp_usd=null`; из `1376` lifecycle rows нет ни
одного `PROVEN` exit/mark (`812 CURRENT_BOOK_CLOCK_INVALID`, `495 fetch
failures`, остальные после закрытия).

Правильный exact settlement:

```text
YES20 payout = $0
FAST settlement PnL = $0 - $1.04983 = -$1.04983
```

Shadow ошибочно посчитал `26 >= 20`, выплатил `296.8` shares и показал:

```text
296.8 - 1.04983 = +$295.75017   # ARTIFACT
```

### CONTROL

При NOAA/WRH confirmation best ask, первые уровни и `$1` fill не изменились:

```text
shares      = 296.8
VWAP        = $0.0033692722
entry fee   = $0.04983
total cost  = $1.04983
settlement  = -$1.04983
```

FAST price advantage, share advantage и settlement advantage равны `$0`.

## FAST / CONTROL / основная Transition V2

| Метрика | London FAST | London CONTROL | Mexico FAST | Mexico CONTROL |
|---|---:|---:|---:|---:|
| VWAP | 0.07619048 | 0.05000000 | 0.00336927 | 0.00336927 |
| Shares | 13.125 | 20.000 | 296.800 | 296.800 |
| Total cost | $1.04619 | $1.04750 | $1.04983 | $1.04983 |
| Достижимый TP25 | нет | нет | нет | нет |
| Realized TP PnL | $0 | $0 | $0 | $0 |
| Shadow reported settlement | +$12.07881 | не считался | +$295.75017 | не считался |
| Correct exact settlement | -$1.04619 | -$1.04750 | -$1.04983 | -$1.04983 |
| Strict executable PnL | NOT PROVEN | NOT PROVEN | NOT PROVEN | NOT PROVEN |

Основная Transition V2 фактически не создала для этих случаев card/position:
оба exact token встречаются `0` раз в
`transition_v2_natural_paper_bridge_v1/state.json`, card journal не содержит
EGLC/MMMX за `2026-08-26`, а оба Source Lead signals имеют
`normal_overlap=false`. Поэтому доказанный вариант C:

```text
Transition V2 actual entry = NO
Transition V2 actual PnL   = $0
```

Это наблюдение относится к фактическому runtime-пути 26 августа; оно не
расширяется до гипотетического поведения другой будущей версии.

Суммарное преимущество FAST над CONTROL по правильному settlement:

```text
FAST:     -$2.09602
CONTROL:  -$2.09733
difference: +$0.00131
```

Временное преимущество WU не создало ни одного доллара прибыли. В Мехико цена
не изменилась; в Лондоне CONTROL был дешевле FAST.

## Почему `+$307.83` раздут

| Проверка | Результат |
|---|---|
| Цена в доли цента | да, Мехико best ask `0.1¢`, VWAP `0.3369¢` |
| Тонкая начальная цена | да; `$1` превратился в `296.8` shares |
| Ask depth на `$1` | сохранена и арифметически достаточна |
| Реальная/stale исполнимость | `NOT PROVEN`: exchange timestamp отсутствует, actual fill отсутствует |
| Decimal/центы | арифметика entry корректна; `0.001` трактуется как `$0.001` |
| Settlement вместо TP | да; TP count и realized TP PnL равны нулю |
| Неправильный settlement predicate | **да, корневая причина** |
| Неправильный source binding | не найден: event-contract и divergence identity указывают NOAA/WRH |
| Повторный учёт | не найден: event/token/station-day уникальны |
| Look-ahead при FAST entry | не найден: model и FAST book существовали до official confirmation |
| Exact `X+1` | доказан в обоих случаях |

Суммарное завышение `309.925` равно ошибочно выплаченному числу shares:
`296.8 + 13.125`.

## Остальные три кейса исходной пятёрки

| Station | Событие | FAST → official lead | Entry | Текущий статус | Чего не хватает |
|---|---|---:|---:|---|---|
| RPLL | `30→31°C`, YES31 | `2414.018s` | 5 shares, VWAP 0.50, cost $2.56250 | PAPER_FILLED | finalized official passport и resolved exact token |
| LTAC | `28→29°C`, YES29 | `1418.684s` | 425.7217 shares, VWAP 0.002349, cost $1.04988 | PAPER_FILLED | finalized official passport и resolved exact token |
| SBGR | `22→23°C`, YES23 | `3444.248s` | 209.48 shares, VWAP 0.004774, cost $1.04976 | PAPER_FILLED | finalized official passport и resolved exact token |

Для всех трёх divergence уже `CONFIRMED`, но official closeout passport имеет
`status=NO_EVIDENCE`, `source_finalized=false`. Они не классифицированы ни как
прибыль, ни как убыток.

## Доказательные verdicts

- `+$307.82898` получено текущей формулой — `PROVEN`.
- Формула неверна для exact bucket — `CONTRADICTED` текущим code path и
  официальными outcomes.
- WU был получен раньше official confirmation — `PROVEN` для двух station-day.
- FAST book связан с exact `X+1`, token, time и hash — `PROVEN`.
- Model card существовал до FAST_OPEN — `PROVEN`.
- Causal ask ladder арифметически поддерживает paper `$1` — `PROVEN`.
- Отсутствие stale quote / реальная исполнимость — `UNPROVEN` из-за пустого
  exchange timestamp и отсутствия actual fill.
- TP был реализован — `CONTRADICTED`: TP count `0`, realized TP `$0`, ни одного
  proven lifecycle exit.
- WU дал положительное торговое преимущество — `CONTRADICTED` на этих двух
  кейсах: correct FAST PnL отрицателен, цена FAST не лучше CONTROL.

## Пути к первичным данным

Server68, read-only evidence:

- `/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1/state.json`
- `/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1/receipts.jsonl`
- `/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1/lifecycle.jsonl`
- `/opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1/latest.json`
- `/opt/weather-hunt/state/server68/outputs/source_divergence_shadow_v1/state.json`
- `/opt/weather-hunt/state/server68/outputs/source_lead_causal_model_v1/state.json`
- `/opt/weather-hunt/new-chat/outputs/official_weather_closeouts/latest.json`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_natural_paper_bridge_v1/state.json`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_canary1_observer_v1/cards.jsonl`

Owning code:

- `core/source_lead_shadow_v1.py:344` — exact bucket ошибочно превращён в
  threshold через `official_max >= target`;
- `core/source_lead_shadow_v1.py:368` — сумма ошибочных closeout PnL;
- `core/operational_edge_shadow_v1.py:622` — `$1`/depth/value evaluation;
- `core/paper_entry_normalization_v1.py:147` — VWAP sizing по ask ladder;
- `core/degree_transition_shadow_contract.py:19` — fee formula.

Публичное официальное подтверждение:

- `https://gamma-api.polymarket.com/events?slug=highest-temperature-in-london-on-august-26-2026`
- `https://gamma-api.polymarket.com/events?slug=highest-temperature-in-mexico-city-on-august-26-2026`

## Ответ на главный вопрос

Если считать по корректным exact outcomes и примерно `$1` gross на вход, в
этих двух случаях WU не дал доказуемой прибыли:

```text
доказуемо заработано: $0.00
corrected paper result if FAST books were executable: -$2.09602
strict executable result: NOT PROVEN
```

Ни Transition V2, ни reached, ни owners, ни позиции, ни runtime PnL в ходе
этого аудита не менялись.
