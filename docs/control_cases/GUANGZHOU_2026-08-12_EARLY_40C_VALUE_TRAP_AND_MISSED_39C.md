# Гуанчжоу / ZGGG — 2026-08-12: дешёвый YES40 вместо центрального YES39

## Что проверяем

**Утверждение:** Polymeteo причинно захватил и исполнимо купил будущую
отображаемую корзину `YES 39°C` до её вертикальной переоценки.

**Вердикт: CONTRADICTED.** Система заранее считала 39°C одним из основных
исходов, но позицию на 39°C не открыла. В `01:35:55` местного времени
`EARLY_RUN_MATCHED` купил `YES40` по 1¢: `P(40)=6.28%`, тогда как
`P(38)=38.77%` и `P(39)=25.06%`. Дешёвый tail выиграл raw-EV ранжирование у
центральных корзин. К скриншоту 39°C отображался по 99.9%, а последняя
доказанная котировка 40°C была bid 0.1¢ и давала full-position mark
`-$0.9545` после затрат.

Отдельное утверждение, что официальный winner уже 39°C, пока **UNPROVEN**:
точный open-day high-water ZGGG равен 39°C и скрин показывает 99.9%, но
official closeout имеет `NO_EVIDENCE / station_day_registered_closeout_not_due`.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-8efd4d4f-c28b-4af3-9991-f172aab80481.png`, SHA256 `717d8ec7…` | 39°C отображается 99.9%; раньше линия долго была около 10–30%, затем волатильность и вертикальный рост | Observed / high; график не доказывает fill |
| Метаданные PNG | Снимок `2026-08-12T10:45:25Z` / `18:45:25` Asia/Shanghai | Observed / high |
| Server68 `weather_reprice_strategy_lab_v1` | Одна уникальная paper-entry group YES40, размноженная на три exit-policy; entry 1¢, 100 shares, fee $0.0495 | Corroborated / high |
| Сохранённая entry probability surface | P38 `38.7651%`, P39 `25.0623%`, P40 `6.2806%` при max31 | Corroborated / high |
| Server68 WU intraday ZGGG | 39°C observation `06:36Z`, first seen `07:50:06Z`; identity PROVEN | Corroborated / high |
| Server68 Airport event | aviation high-water39 PROVEN, но WU proof `NO_EVIDENCE`: receipt age 10.15m выше freshness gate | Corroborated / high |
| Server68 official closeout | closeout ещё не due; официальный winner отсутствует | Corroborated / high |

Не сохранён точный ранний стакан 39°C в самой entry evaluation. Поэтому
скрин подтверждает направление и поздний исход рынка, но не позволяет назвать
реалистичный ранний fill 39°C. Этот пробел сохраняется честно.

## Что происходило

Станция `ZGGG`, часовой пояс `Asia/Shanghai` (UTC+8), native unit °C.

| UTC / Гуанчжоу | Что было известно тогда | Рынок / модель | Действие Polymeteo |
|---|---|---|---|
| **17:35:55Z Aug11 / 01:35:55 Aug12** | running max31; `BEFORE_EXPECTED_WINDOW`; heating `UNCERTAIN` | P38 38.77%, P39 25.06%, P40 6.28%; YES40 bid/ask 0.3/1¢ | **Куплен YES40**, не 38/39 |
| 06:10:53Z / 14:10:53 | operational max36; источник observation02:30Z сильно отставал | P38 39.77%, P39 29.08%, P40 7.75%; 38 ask61¢, 39 ask48¢, 40 ask3.8¢ | 38/39 уже без положительного edge; новый40 заблокирован занятой lane |
| 06:36Z / 14:36 | WU daily history позже показывает первый39 print | В Polymeteo receipt ещё отсутствует | Нельзя переносить39 назад в решение |
| 07:10:57Z / 15:10:57 | operational max38, `HEATING_LIMITED` | P39 49.72%; book39 bid/ask98/99¢; P40 13.24%, ask2.3¢ | 39 уже практически не купить с edge; 40 остаётся tail |
| 07:50:06Z / 15:50:06 | exact collector впервые получает max39 | Рынок уже переоценён | Timing edge потерян |
| 09:46Z / 17:46 | последняя доказанная 40°C bid0.1¢ | full position mark `-$0.9545`; max proven exit ранее `+$0.7573` | TP90 не достигнут; HOLD остаётся adverse |
| 10:45:25Z / 18:45:25 | пользовательский скрин | displayed39=99.9% | official settlement pending |

## Альтернативные объяснения

1. **Raw-EV price bias выбрал лотерейный tail.** Это главное объяснение:
   модельная вероятность40 была в 4–6 раз ниже центральных38/39, но цена1¢
   создала огромный номинальный payout multiple.
2. **39°C мог быть слишком дорог уже ночью.** Это возможно и остаётся
   неизвестным без точного раннего book39. Поэтому мы доказываем неправильный
   выбор фактической позиции, но не выдумываем прибыльный fill39.
3. **Поздний скачок вызван новым физическим39 print.** Поддерживается WU
   observation06:36Z, однако collector увидел его через74 минуты. Рынок мог
   иметь более быстрый источник.
4. **График мог отражать thin book.** Ослабляется устойчивым поздним 99.9% и
   exact max39, но без trade tape окончательно не исключается.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | partial | ранняя поверхность держала39 вторым основным исходом; позже P39 выросла до49.72% | selector предпочёл хвост40; official pending |
| Timing edge | no | exact39 observed06:36Z, first seen07:50Z | receipt lag74м06с; к receipt 39 уже почти99¢ |
| Execution edge | yes только для40 | 1¢, 100 shares, глубокий ask, min5 | ранняя исполнимость39 не сохранена; 40 оказался adverse |

## Что взяли и упустили

- Live/real сделок не было.
- Фактически взят один уникальный paper-вход YES40; три строки — это три
  exit-policy над тем же входом, их нельзя складывать.
- Максимальный доказанный бумажный выход40 был `+$0.7573`, но TP90 не
  исполнился; поздний mark всей позиции `-$0.9545`.
- YES39 не взят ни строгим Airport-контуром, ни reprice lab.
- Классификация39: **missed by logic/ranking, execution unproven**.
- Классификация40: **captured and executable, adverse tail selection**.

## Ограниченные контрфакты

| Сценарий | Разрешённая информация | Решение | Валидность |
|---|---|---|---|
| Фактический | ранняя probability + book40 | купить40 по1¢ | PROVEN paper, late mark −$0.9545 |
| Central-bucket guard | та же ранняя поверхность | не разрешать40 как единственный вход, если он вне top-2 и P40/Pmodal≈0.162 | valid shadow hypothesis; результат39 неизвестен без book |
| Купить39 по графику задним числом | поздний screenshot | купить неизвестно где | invalid / hindsight-only |
| Ждать exact39 receipt | first-seen07:50Z | no-entry при дорогом39 | valid conservative baseline |

## Связь с прошлыми случаями

Ближайшие по механизму:

- [`JEDDAH_2026-08-11_MODAL_PRICE_DISLOCATION_40C.md`](JEDDAH_2026-08-11_MODAL_PRICE_DISLOCATION_40C.md): modal40 был полезным, но прежняя система ранее заняла lane дешёвым38. Там central/modal guard помог бы найти правильную ступень.
- [`CHENGDU_2026-08-12_MISSED_38C_AND_FAST_UPPER_OVERSHOOT_39C.md`](CHENGDU_2026-08-12_MISSED_38C_AND_FAST_UPPER_OVERSHOOT_39C.md): дешёвый upper39 обогнал достигнутую38 после fast-source advance и оказался adverse.
- [`GUANGZHOU_2026-08-04_CONFIRMED_32C_PRICE_CRASH.md`](GUANGZHOU_2026-08-04_CONFIRMED_32C_PRICE_CRASH.md): тот же station ZGGG, но другой слой отказа — main chain source missing после физического32.

В узком reviewed cohort `central/modal bucket известен, но дешёвый более дальний
tail получил капитал` сейчас **3/3** matching detailed cases: Jeddah Aug11,
Chengdu Aug12, Guangzhou Aug12. Это не оценка всей стратегии, а только три
детально восстановленных случая этого механизма.

По ZGGG source-integrity cohort Aug4/Aug12 проблема интеграции повторилась
**2/2**, но не одинаково: Aug4 источник отсутствовал, Aug12 точный collector
работал, а embedded Airport proof устарел на 10.15 минуты и fail-closed.

Learning fingerprint:

- `case_id`: `guangzhou-2026-08-12-early-40c-value-trap-missed-39c`
- `station_icao`: `ZGGG`
- `market_date`: `2026-08-12`
- `claim_under_test`: Polymeteo captured executable YES39 before repricing
- `weather_regime`: strong continental heating / late extra degree
- `information_trigger`: early run probability then delayed exact39 receipt
- `failure_layer`: signal ranking + timing/source integration
- `failure_mode`: raw-EV cheap upper-tail dominance over central buckets; delayed exact receipt
- `opportunity_status`: 39 missed by logic; 40 captured adverse
- `weather_edge`: partial
- `timing_edge`: no
- `execution_edge`: yes40 / unknown39
- `evidence_grade`: confirmed paper and source / official pending
- `repair_hypothesis`: top-k/modal constrained allocation plus tail-lottery lane and receipt-lag audit
- `repair_test_status`: forward_pending

## Проверка прежнего исправления

- Run-matched calibration **работала**: она заранее показывала38/39 как
  центр распределения. Проблема возникла после probability layer.
- Book/min-order/fee repair для40 **работал**: paper fill40 реалистичен.
- Strict Airport freshness gate **сработал безопасно** и не выдал stale WU
  receipt за разрешение. Этот safeguard сохраняем.
- Но selector не ограничивал капитал по probability rank/modal distance. Этот
  пробел повторяется после предыдущих tail-case уроков; гипотеза guard остаётся
  `forward_pending`, а не «fixed».

## Следующий честный тест

Не менять production по одному скрину. Добавить только shadow-сравнение:

1. `CENTRAL_VS_TAIL_ALLOCATION_V1`: одновременно считать baseline raw-EV,
   modal/top-2 only и отдельную tail-lottery lane.
2. Запрещать tail занимать единственную station-day slot; максимум отдельный
   фиксированный маленький paper-budget, без live authority.
3. Перед tail требовать probability-rank, ratio `Ptail/Pmodal`, distance от
   current max, remaining-heat и source-arrival lag; пороги заморозить до
   forward cohort.
4. Набрать минимум20 независимых station-days. Метрики: official after-cost
   PnL, exact-winner capture, Brier/log loss, tail hit-rate, результат без
   крупнейшего winner и missed central bucket rate.
5. Stop/rollback: central guard ухудшает official PnL/proper score или блокирует
   доказанные adjacent upper cases Shenzhen Aug11–12.

## Статус

`CONTRADICTED captured39 / adverse executable40 captured / displayed39 and
exact open-day max39 / official pending / recurring cheap-tail allocation
failure / no production strategy change`.
