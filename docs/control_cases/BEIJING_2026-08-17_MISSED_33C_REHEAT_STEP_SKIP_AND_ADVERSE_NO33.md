# Пекин / ZBAA — 2026-08-17, пропущенный YES 33°C и adverse NO после достигнутых 33°C

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо открыть paper `YES 33°C`
ниже `10¢` до рывка рынка, но основной Cycle 5/6 этого не сделал.

**Вердикт: PARTIAL.** Исполнимое окно `YES 33°C` доказано: сохранённые книги
показывают ask не выше `10¢` с `05:50Z` до `07:15Z`, включая глубокий ask
`2¢` в `06:10Z`. Но до `07:30Z` settlement-aligned ZBAA подтверждал максимум
только `31°C`; будущий перескок сразу `31→33°C` нельзя переносить назад во
времени. Поэтому execution edge доказан, а достаточный причинный weather edge
на +2 корзину — только частично.

Главное фактическое упущение: ни Cycle 5, ни Cycle 6 transition/rotation, ни
lag receiver не открыли `YES 33`. Отдельный station-jump observer видел 33°C
раньше по `34–52¢`, но не мог исполнить $1 из-за minimum order. Когда цена
позже стала дешёвой, новый сигнал на +2 корзину не сформировался.

Отдельный новый дефект shadow-обучения: после settlement-aligned наблюдения
`33°C` broad jump observer открыл `NO 33` по `3.9¢`, а также `YES 34/35`.
Это не live и не Cycle 6 PnL, но такие ветки нельзя использовать как
положительное обучение reached/transition стратегии.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-985f…png`, SHA256 `936f31f9…` | 33°C отображается 99.9%; перед финальным рывком линия падала почти к нулю | Observed / high для UI |
| Скрин `codex-clipboard-36c…png`, SHA256 `de340945…` | YES32 колебался примерно 15–57% и закрылся около0; панель 33°C показывает100% и `+81%` | Observed / high для UI |
| server68 temperature-ladder journal, token YES33 `954722…44855` | Точные bid/ask/depth: ask10¢ в05:50Z, 2¢ в06:10Z, 0.9¢ в06:30Z, 2.3¢ в07:00Z, 9¢ в07:15Z, 90¢ в07:30Z | Corroborated / high |
| `wu_intraday_station_observations/state.json` | ZBAA: max31 в05:00Z; охлаждение до30; снова31 в07:00Z; затем прямой print33 в07:30Z | Corroborated / high |
| `station_max_jump_forward_cohort_v1/state.json` | При jump30→31 observer оценил P33=`34.69821%`, но видел ask52¢ и min-order block; после jump31→33 купил shadow NO33 по3.9¢ | Corroborated / high |
| Cycle 5/6 transition, rotation и lag states | Для ZBAA/17 Aug нет opportunity/position на YES33 | Corroborated / high |
| official closeout passport, `10:52:47Z` | Day ещё не закрыт; official max отсутствует, статус `NO_EVIDENCE` | Corroborated / high |

Файловые времена скринов: `11:04:30Z` и `11:05:05Z` (proxy capture).
Станция — ZBAA, timezone `Asia/Shanghai`, правило рынка `nearest_integer`.
Часовой пояс шкалы графика неизвестен.

## Что происходило

| UTC / Beijing | Что было известно тогда | Рынок YES33 | Действие системы | Класс |
|---|---|---|---|---|
| 03:01 / 11:01 | max30→31, `HEATING_CONTINUES`, до median peak около229 минут; модель P33=34.70% | bid/ask49/52¢ | observer видит terminal33, но $1 даёт меньше5 shares; observation-only | causal / confirmed |
| 05:00–05:50 / 13:00–13:50 | settlement max31; будущий 33 неизвестен | ask падает до10¢, top size13 | основной Cycle5/6 и jump lane не создают свежий YES33 | causal / confirmed |
| 06:00–06:30 / 14:00–14:30 | температура откатилась до30 после max31 | ask12¢→2¢→0.9¢, глубокая книга | технически исполнимо, но покупать только по цене было бы hindsight | causal / confirmed |
| 07:00–07:15 / 15:00–15:15 | температура снова31: первый видимый reheat, но +2 jump ещё не доказан | ask2.3¢→2.1¢→9¢ | причинная гипотеза усилилась, однако ни rotation, ни lag, ни transition не открыли 33 | causal / partial |
| 07:30 / 15:30 | settlement-aligned источник впервые печатает33, перескочив32 | bid/ask88.9/90¢ | дешёвое окно закрывается | causal / confirmed |
| 07:45 / 15:45 | reached max33 уже известен | YES33 bid/ask96.1/97.8¢; NO33 avg ask3.9¢ | jump observer открывает paper NO33, YES34 и YES35; YES33 blocked по min-size | causal / confirmed |
| 11:04–11:05 / 19:04–19:05 | рынок почти уверен в33 | UI33 99.9–100%, 32 ниже1% | official settlement ещё pending | observed / confirmed UI only |

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|
| Market overreacted to cooling, оставив 33 дешёвым перед reheat | max31→30→31, длинное окно2–10¢, затем jump33 | exact +2 jump не был известен до07:30 | 1 |
| Падение цены было просто тонкой книгой/одной сделкой | график резко проваливается | книги показывают реальный ask и достаточный размер, включая 133.99 shares по2¢ | 3 |
| Основная архитектура умеет только exact-next и потому сознательно не брала +2 | нет Cycle5/6 candidate; на05:00 current max31, next=32 | рынок иногда перескакивает градус между WU отсечками; terminal surface ранее держал P33 34.7% | 2 |
| NO33 после print33 — разумный upper-NO | дешёвая противоположная сторона | exact settlement-authorized bucket уже достигнут; NO current token проигрывает при неизменном official max | 4, adverse shadow branch |

## Три преимущества

| Edge | Наличие | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | **partial** | ранняя P33=34.7%, later reheat31, большой остаток до peak | нет свежего causal +2/step-skip probability в дешёвом окне |
| Timing | **partial** | reheat31 известен в07:00Z, рынок ещё2.3¢ | pipeline не связывает reheat с ранее оценённой terminal/+2 корзиной |
| Execution | **yes** | ask≤10¢ и min-size/depth с05:50 до07:15 | основной strategy lane не создал кандидата |

## Что взяли и упустили

- **YES33:** missed by logic/coverage; исполнимое окно доказано, selector edge PARTIAL.
- **YES31:** broad jump observer действительно открыл reached/current YES31 по12¢;
  это отдельная early paper ветка и не компенсирует пропуск winner.
- **NO33 после print33:** captured and executable, но adverse относительно уже
  достигнутой settlement корзины; official outcome pending.
- **YES34/35 после print33:** exploratory upper-tail paper, не Cycle6 и не
  доказательство прибыли.
- Реальных ордеров, risk и Telegram изменений не было.

Теоретический контрфакт по книгам: $1 по ask2¢ в06:10Z купил бы50 shares;
с fee total cost около `$1.049`. Выход по bid96¢ в07:45Z дал бы около
`+$46.86` after cost/fee. Это **не фактический PnL** и не валидирует selector:
в06:10Z температура откатилась до30, а будущий jump33 был неизвестен.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `beijing-2026-08-17-missed-33c-reheat-step-skip-adverse-no33`
- `station_icao`: `ZBAA`
- `market_date`: `2026-08-17`
- `claim_under_test`: executable YES33 below10¢ existed before repricing and was missed
- `weather_regime`: heating, midday cooling, reheat, sparse-observation step-skip31→33
- `information_trigger`: reheat to prior max plus terminal probability/value divergence
- `failure_layer`: signal/selector and shadow-label integrity
- `failure_mode`: exact-next pipeline loses terminal +2 candidate during reheat; current-NO remains eligible after exact reached print
- `opportunity_status`: missed by logic/calibration; official pending
- `weather_edge`: partial
- `timing_edge`: partial
- `execution_edge`: yes
- `evidence_grade`: confirmed execution/process; official pending
- `repair_hypothesis`: `REHEAT_TERMINAL_VALUE_BRIDGE_V1` plus `REACHED_CURRENT_NO_INVALIDATION_V1`
- `repair_test_status`: `forward_pending`

Механизм выбора соседних корзин повторяется в пяти подряд рассмотренных Beijing
station-days Aug13–17 (`5/5`): Aug13/14/15/16 и этот кейс имеют отсутствие
фактического winner в основной выбранной линии либо соседние/terminal позиции.
Это не пять независимых доказательств одного и того же causal edge: denominator
ограничен просмотренными Beijing cases и часть исходов до этого дня описана по
UI/observer, а не official settlement.

Ближайшие случаи:

1. Beijing 12 Aug — правильная ранняя корзина была исполнима, но выброшена
   calibration gate; позднее красивое дно не имело causal weather proof.
2. Beijing 14–16 Aug — повторный selector/coverage miss победившей корзины.
3. Hong Kong 17 Aug — exact-next winner был доказан источником заранее, но не
   дошёл в Cycle5/6 evidence path. Здесь источник ZBAA доступен, но проблема уже
   в step-skip/reheat selector bridge.
4. Karachi 17 Aug — min-order корректно блокировал дорогую корзину; Пекин
   отличается длинным дешёвым и полностью исполнимым окном.

## Проверка прежнего исправления

- Atomic token identity, station mapping, book freshness, depth, fees и
  official-closeout separation сработали: **supported, сохранить**.
- Exact-next Cycle6 не получил честного exact-next события на33 до самого
  print33; это не доказательство поломки его базового правила.
- Rotation/lag bridge не создали возможность во время reheat: для +2
  step-skip механизма прежнее исправление **не тестирует нужную информацию**.
- Broad jump forward cohort сохранил доказательства, но adverse `NO current`
  после exact reached print показывает дефект labels/eligibility: **weakened**.

## Следующий честный тест

Paper/shadow-only `REHEAT_TERMINAL_VALUE_BRIDGE_V1` с новой activation boundary:

1. Хранить terminal/+2 probability и книгу при последнем доказанном heating
   jump, но никогда не переносить старую цену.
2. После охлаждения требовать свежий settlement-aligned reheat к прежнему max,
   положительный remaining-peak window и свежий $1 VWAP/min-size.
3. Открывать отдельную диагностическую +2 позицию только если свежая terminal
   probability снова выше after-cost ask; обычный exact-next Cycle6 не менять.
4. Любой новый `NO current bucket` после settlement-authorized exact reached
   print маркировать invalid/observation-only, не paper entry.
5. Минимум 20 независимых station-days; отдельно считать official settlement,
   realized paper TP и open mark. Stop, если линия хуже no-trade after costs или
   winner concentration делает результат зависимым от одного случая.

## Статус

`PARTIAL causal YES33 claim / PROVEN executable window / PROVEN main-cycle miss / PROVEN adverse shadow NO33 / official settlement pending / forward repair only`.
