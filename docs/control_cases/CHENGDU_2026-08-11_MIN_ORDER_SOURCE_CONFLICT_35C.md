# Чэнду / ZUUU — 2026-08-11, победивший 35°C между min-order и конфликтом источников

## Что проверяем

**Утверждение:** Polymeteo причинно распознал 35°C до позднего движения рынка,
но не создал paper-позицию из-за фиксированного бюджета $1, минимального размера
ордера 5 акций и ценового cap; позднее fast-source ошибочно/временно перевёл
операционный максимум на 36°C и направил следующую paper-позицию в 36°C.

**Вердикт: PARTIAL.** Совпавшие по времени run-matched вероятность, стакан и
физический режим доказывают реальное бумажное окно на 35°C. Но официальный
weather closeout ещё не наступил, а jump-lifecycle не имел собственной
forward-оценки вероятности перехода. Поэтому это доказанный execution-policy
miss и source-conflict, но пока не доказанная официальная прибыльная сделка.

Статус случая: `partial`, paper/shadow only. Live, orders, risk и Telegram не
менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Пользовательский скрин `codex-clipboard-6c7fae50-f7ee-4cb1-9ced-6e89e3288568.png` | 35°C отображается около 99.9%; поздний подъём прошёл через несколько откатов, а не один вертикальный принт | Observed / high; не доказывает fill или официальный settlement |
| Server68 `outputs/temperature_ladder_books/books_2026-08-11.jsonl` | В 03:20:56Z YES 35°C имел bid 20¢ / ask 23¢; на лучшем ask было ровно 5 акций, min order 5 | Corroborated / high |
| Server68 `outputs/weather_reprice_strategy_lab_v1/state.json` | При переходе max 32→34 run-matched P(35) выросла с 16.67424% до 39.224848%; фактической 35°C позиции нет | Corroborated / high |
| Server68 `outputs/station_max_jump_forward_cohort_v1/state.json` | `JUMP_PLUS_1_YES` на 35°C появился в 03:19:41Z при `HEATING_CONTINUES`, но $1 покупал меньше 5 акций; transition probability ещё `NO_EVIDENCE` | Corroborated / high |
| Server68 `outputs/station_jump_transition_lifecycle_v1/state.json` | 35°C отвергнут по `order_minimum_not_met`, `source_entry_not_executable`, price cap и invalid size | Corroborated / high |
| Server68 `outputs/source_aligned_v12_shadow/latest.json` | Exact-history: 35°C в 04:00Z, впервые получено в 04:15:06Z; station-day max сейчас 35°C | Corroborated / high |
| Server68 `outputs/temperature_ladder_books/books_2026-08-11.jsonl` | В 05:00:55Z fast current кратко дал 36°C, тогда как exact-history оставался на 35°C | Corroborated / high |
| Server68 `outputs/official_weather_closeouts/latest.json` | `ZUUU|2026-08-11` ещё `NO_EVIDENCE`: `station_day_registered_closeout_not_due` | Corroborated / high |

Неизвестно: часовой пояс шкалы Polymarket и официальный settlement. Финальные
99.9% на странице не считаются официальным исходом.

## Что происходило

Время станции: `Asia/Shanghai` (UTC+8).

| UTC / Чэнду | Что было известно тогда | Рынок YES 35°C | Действие Polymeteo |
|---|---|---:|---|
| 02:30 / 10:30 | retained observation 32°C, operational max 32°C | ask 29¢ | 35°C ещё не имел причинного transition probability |
| 02:56 / 10:56 | fast max стал 33°C; прогрев продолжался | ask 30¢ | продолжение наблюдения |
| 03:00–03:20 / 11:00–11:20 | exact print 34°C; `HEATING_CONTINUES`; ожидаемый p50 пика 15:45 local | ask прошёл 29¢ → 24¢ → 22–23¢ | появился `JUMP_PLUS_1_YES 35°C` |
| **03:20:56–03:21:16 / 11:20:56–11:21:16** | run-matched P(35)=**39.224848%**, max 34°C | **bid 20¢ / ask 23¢**, top ask **5 акций** | $1 давал 4.3478 акции и был отвергнут; cap 20¢ также блокировал вход |
| 03:25–03:45 / 11:25–11:45 | тот же причинный режим и P(35) | ask 26–32¢ | min-size 5 всё ещё требовал больше $1; входа нет |
| 03:50 / 11:50 | прогрев ещё не завершён | ask 40¢ | после fee adaptive-minimum edge почти исчез |
| 04:00–04:15 / 12:00–12:15 | exact history напечатал 35°C в 04:00; collector впервые увидел его в 04:15:06 | рынок уже быстро дорожает | подтверждение пришло после дешёвого окна |
| 04:05 / 12:05 | P(35)=39.224848% всё ещё сохранена | bid 44¢ / ask 50¢ | model-revision retry окончательно блокируется: дорого, min order и отрицательный edge |
| 04:50 / 12:50 | fast current=35, fast max=35, exact max=35 | bid 77¢ / ask 83¢ | победившая ступень уже дорогая |
| **05:00 / 13:00** | fast current/max внезапно 36°C; exact-history по-прежнему max35 | 35°C ask 86¢ | Strategy Lab открывает **YES 36°C по 18¢**, а не 35°C |
| 08:31 / 16:31 | exact max остаётся35; fast high-water36 уже охлаждается | 35°C около 99¢ | paper 36°C имеет исполнимый bid 0.1¢ и mark около −$1.036 |
| 09:04 / 17:04 | пользовательский скрин | 35°C 99.9% | official closeout всё ещё pending |

## Почему мы не взяли 35°C

Это не один фильтр и не отсутствие распознавания:

1. **Weather edge был.** Run-matched слой поднял P(35) до 39.22% при max34 и
   продолжающемся прогреве.
2. **Фиксированный $1 не соответствовал биржевому минимуму.** При ask23¢ нужно
   было купить минимум 5 акций: book cost $1.15, а не $1.
3. **Жёсткий cap 20¢ был ниже рынка всего на 3¢.** Он заблокировал даже
   потенциально положительную сделку, вместо ограничения по after-cost EV и
   максимальному капиталу.
4. **Два вероятностных контура не были связаны.** Jump-lifecycle правильно не
   подменял отсутствующую transition probability терминальной P(35), тогда как
   reprice-layer уже имел settlement P(35), но не смог применить её к
   exchange-valid минимальному ордеру.
5. **Поздний источник увёл выбор выше.** Fast current дал 36°C, не подтверждённые
   exact-history. После этого модель открыла 36°C, который на текущем рынке
   почти обнулился.

## Альтернативные объяснения

1. **Fast 36°C был реальным минутным пиком, отсутствующим в почасовой exact
   history.** Это возможно; поэтому его нельзя объявлять ошибкой источника до
   official closeout. Но нельзя и считать доказанным settlement-фактом.
2. **Рынок заранее видел 35°C через более быстрый feed.** Движение усилилось до
   прихода exact-history 35°C. Конкретный внешний feed не установлен.
3. **Переоценка была тонкой.** Не подтверждается полностью: в 03:20 на лучшем
   ask было ровно 5 акций, то есть минимальный ордер был возможен, но запас
   ликвидности был минимальным.
4. **Скрин/UI показывает не официальный исход.** Это остаётся возможным;
   официальный паспорт пока `NO_EVIDENCE`.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | yes, provisional | P(35)=39.224848%, `HEATING_CONTINUES`, max34 | official outcome pending; transition-specific probability не набрана |
| Timing edge | partial | сигнал появился до exact print35 и до вертикального движения | рынок уже стоил23¢, а не однозначный дешёвый хвост |
| Execution edge | partial | 5 акций были доступны по23¢ | фиксированный $1 ниже min; исполнение требовало $1.15 book cost |

## Что взяли и упустили

- Реальных/live-сделок не было.
- Экспериментальные контуры открыли overlapping paper exposures на ≤31, 32,
  33, 34 и позднее 36°C. Они не складываются как независимый портфель.
- Победившего по скрину YES 35°C среди открытых paper-позиций нет.
- Это `missed by execution policy`: модель распознала ступень, но fixed-$1 и
  cap20 не позволили сформировать биржевой минимальный ордер.
- Поздний YES36 — отдельный `source conflict miss`: fast-only advance получил
  денежную paper-интерпретацию до согласования с exact-history.

## Ограниченные контрфакты

Расчёты используют сохранённый ask, биржевой минимум и 5% fee formula. Это не
утверждение о фактическом fill.

| Сценарий | Вход | Итог | Результат | Валидность |
|---|---|---|---:|---|
| Фактический 35°C | входа нет | — | $0 по 35°C | proven |
| Adaptive minimum | 03:20:56Z, 5 акций ×23¢ = $1.15; fee $0.044275; total $1.194275 | если официальный winner35 | **+$3.805725** | executable counterfactual; outcome pending |
| Причинный EV | тот же вход, P(35)=39.224848% | ожидаемый payout $1.961242 | **+$0.766967** | causal model counterfactual |
| Поздний retry | 04:05Z, ask50¢, minimum 5 | ожидаемый payout при той же P | около **−$0.601** | правильно пропущен |
| Фактический paper36 | 05:00Z, $1 по18¢ + fee | текущий bid0.1¢ | mark около **−$1.036** | current executable mark; official pending |

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `chengdu-2026-08-11-min-order-source-conflict-35c`
- `station_icao`: `ZUUU`
- `market_date`: `2026-08-11`
- `weather_regime`: continental humid heating / one-more-degree / expected peak window
- `information_trigger`: max34 + model revision toward35 before exact print35
- `failure_layer`: execution policy + source reconciliation
- `failure_mode`: fixed stake below min order; price cap not EV-aware; fast-only extra degree
- `opportunity_status`: missed by execution policy
- `weather_edge`: provisional yes
- `timing_edge`: partial
- `execution_edge`: partial
- `evidence_grade`: partial
- `repair_hypothesis`: adaptive-minimum forward cohort plus fast-vs-exact advance quarantine
- `repair_test_status`: forward_pending

Сравнение:

1. [`BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md`](BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md):
   в Пусане была исполнимая цена, но не было нового trigger; в Чэнду trigger и
   P(35) были, а fixed-$1 не проходил min order.
2. [`SEOUL_2026-08-11_SOURCE_LAG_UPPER_BIAS_33C.md`](SEOUL_2026-08-11_SOURCE_LAG_UPPER_BIAS_33C.md):
   в Сеуле калибровка недооценила winner; в Чэнду калибровка winner распознала,
   но execution/source layers повели позицию мимо него.
3. Старый `chengdu-2026-07-24` задавал тот же вопрос про достижимость следующей
   ступени, но не имеет восстановленного causal passport. Повторяемость для
   ZUUU пока `1 proven-current + 1 incomplete prior`, а не готовое городское
   правило.

## Проверка прежнего исправления

- Run-matched calibration repair сработал: 35°C получил 39.22%, несмотря на
  старый uncalibrated book proxy около 0.18%.
- Jump atomic repair сработал: `+1` ступень и точный стакан сохранены.
- Min-order safeguard сработал технически правильно: он не притворился, что
  $1 можно исполнить. Пробел — отсутствие отдельного bounded adaptive-stake
  paper-контракта.
- Exact-history contour сохранил 35°C, но текущий fast-only advance до36 всё ещё
  смог породить paper-вход. Значит source-conflict quarantine не завершён.

## Следующий честный тест

Две paper/shadow гипотезы, без изменения production thresholds:

1. `MIN_ORDER_ADAPTIVE_REPRICE_V1`: когда fixed-$1 не проходит min order,
   вычислять минимальный exchange-valid cash, fee и after-cost EV; только
   журналировать кандидата в отдельную forward-когорту с заранее ограниченным
   капиталом. Не считать fixed price cap достаточной причиной, если EV остаётся
   положительным.
2. `FAST_EXACT_ADVANCE_CONFLICT_V1`: новый fast-only градус, который выше
   exact-history high-water, маркировать provisional; отдельно сравнивать
   немедленный вход, повторное fast-подтверждение и ожидание exact-history.

Нужно минимум 20 независимых station-days на каждую гипотезу. Успех adaptive
minimum: положительный official HOLD PnL и результат без крупнейшего случая.
Успех source conflict: меньше ложных верхних ступеней без пропуска реальных
быстрых максимумов. До этой серии production-фильтры не менять.

## Статус

`partial / displayed winner 35°C / official outcome pending / forward tests pending`.
