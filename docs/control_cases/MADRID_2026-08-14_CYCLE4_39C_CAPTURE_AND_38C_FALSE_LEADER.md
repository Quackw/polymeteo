# Мадрид / LEMD — 14 августа 2026: Cycle 4 взял 39°C до переворота

## Что проверяем

**Claim:** Cycle 4 причинно и реалистично открыла `YES 39°C` до финального
переворота, с соблюдением minimum order и сохранённым стаканом.

**Verdict: PROVEN, high confidence.** `PERSISTENT_VALUE_TOP2` открыла одну
экономическую группу YES39 в `2026-08-14T10:30:35Z` по VWAP `17.142857¢`.
`$1` купил `5.83333333` shares при min size `5`; exact LEMD source receipt был
GREEN и разрешал paper-вход. Это произошло за 4ч35м до рыночного скачка
примерно `12¢ → 98¢` и за 4ч44м до fast observation 39°C.

TP25/50/90 подтверждены исполнимыми bid и дали альтернативные after-cost
результаты `+$0.30537 / +$0.70451333 / +$4.48638666`. HOLD сейчас только mark
`+$4.78578`; official settlement ещё не наступил. Эти политики нельзя складывать.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Full screenshot, SHA256 `24a37b29…f7fe5` | 39°C displayed100%; 38 и нижние корзины около нуля | observed / high для UI |
| YES38 screenshot, SHA256 `c9a91cf8…12fc0` | 38°C поднимался примерно к90%, затем обнулился | observed / high для формы, не fill |
| PNG mtimes | captures `19:40:46Z` и `19:41:05Z`, около21:41 Madrid | observed / high |
| server68 `weather_reprice_strategy_lab_v1/state.json` | exact Cycle4 entry, probability, GREEN authority, fee, shares, TP и marks | frozen paper primary / high |
| server68 `temperature_ladder_books/books_2026-08-14.jsonl` | 239 exact books для YES38 и YES39; $1 VWAP, depth, min size, reprice | market primary / high |
| server68 `wu_fast_current_snapshots_2026-08-14.jsonl` | causal LEMD max32→33→34→36→37→38→39 clocks | source receipts / high, operational only |
| server68 `station_max_jump_forward_cohort_v1` | higher-step39 был observation-only по15¢; current39 увиден уже по98¢ | frozen forward / high |
| Official closeout passport | settlement ещё не due | corroborated / high |

График не показывает cursor timestamps и его timezone остаётся `pending`.
Причинные цены и часы взяты только из timestamped journals.

## Что происходило

Часовой пояс LEMD: `Europe/Madrid` (UTC+2). Нативная единица Celsius,
nearest-integer exact buckets.

| UTC / Madrid | Что было известно | Рынок / действие | Вывод |
|---|---|---|---|
| 10:15 / 12:15 | LEMD max32; receipt GREEN | YES39 bid/ask15/17¢; $1 VWAP17.142857¢, 5.833 shares | Cycle4 entry создан в10:30:35Z |
| 10:45 / 12:45 | fast max33 | YES39 ещё в диапазоне20–27¢ | winner уже удерживается |
| 11:05 / 13:05 | heating продолжается | TP25 закрывается по avg bid24¢ | `+$0.30537`, отдельная policy lane |
| 11:45 / 13:45 | fast max36 | позиция остаётся открытой в других lanes | ранний вход не был post-hit догонкой |
| 12:34 / 14:34 | fast max37 | jump-shadow видит39 как +2 по22¢, min order не проходит | main Cycle4 уже имеет39 |
| 13:34 / 15:34 | fast max38 | jump-shadow +1 YES39 по15¢, 6.667 shares | новая shadow observation, не второй экономический вход |
| 14:26 / 16:26 | max38 | TP50 закрывается по avg bid31¢ | `+$0.70451333` |
| 15:00 / 17:00 | fast source ещё max38 | YES38 bid/ask89/92¢; YES39 bid8¢, $1 VWAP12.037¢, 8.308 shares | последний доказанный дешёвый winner book |
| 15:05 / 17:05 | 39 ещё не получен нашим fast collector | YES38 ask1¢; YES39 bid/ask95/98¢ | market flip произошёл между двумя 5-min books |
| 15:06 / 17:06 | рынок уже переоценён | TP90 закрывается по avg bid95¢ | `+$4.48638666` |
| 15:14 / 17:14 | fast LEMD впервые показывает39 | YES39 уже98–99¢ и ниже min5 для $1 | reached-entry опоздал, early entry сохранил движение |
| 19:40 / 21:40 | screenshot | 39°C displayed100%, 38°C ниже1% | official всё ещё pending |

Рынок переоценился примерно за девять минут до нашего fast 39 observation.
Поэтому финальный jump не доказывает source-lag arbitrage. Доказанный edge здесь
другой: модель купила exact39 заранее при GREEN max32.

## Альтернативные объяснения

1. **Модель действительно заранее оценила верхнюю корзину лучше рынка.**
   Поддержано P39=`28.587439%` против VWAP17.14¢ и сохранённым входом.
2. **Это один удачный экстремальный winner.** Пока не отвергнуто; положительный
   результат Madrid Cycle4 полностью сконцентрирован в одной entry group.
3. **Рынок отреагировал на источник быстрее нашего fast collector.** Вероятно
   для финальной свечи: reprice в15:05Z, наш 39 —15:14:52Z. Нужен независимый
   source-publication clock, чтобы установить механизм.
4. **38°C был лучшим поздним входом.** Противоречит исходу; его высокий bid89¢
   в15:00 был опасной ложной уверенностью непосредственно перед collapse.

## Три преимущества

- **Weather edge: да, forward paper.** P39=28.587439% при стоимости17.14¢,
  exact LEMD and GREEN authority; expected settlement PnL `+$0.62617` на входе.
- **Timing edge: да.** Вход сделан за4ч35м до финального reprice и за4ч44м до
  fast39 observation.
- **Execution edge: да для `$1`.** 5.833 shares ≥ min5, full fill, spread2¢,
  fee4.143¢; `$10` также полностью моделируется по VWAP19.914063¢, но не является
  отдельной сделкой.

## Что взяли и упустили

- Cycle4 YES39: **captured and executable**.
- Cycle4 YES38: позиции нет; поздний ложный лидер не создал убыток этой когорте.
- TP25 `+$0.30537`, TP50 `+$0.70451333`, TP90 `+$4.48638666` — три
  альтернативных полного выхода одной entry group.
- SPLIT mark `+$2.47073166` и HOLD mark `+$4.78578` — альтернативы, не
  дополнительная прибыль.
- Realized paper result зависит от заранее выбранной policy. Нельзя взять TP25,
  TP50, TP90 и HOLD одновременно.
- Official result/PnL: `NO_EVIDENCE_pending`.
- Legacy pre-cycle `≤35°C` — отдельная проигрышная entry group. Она не относится
  к Cycle4, но остаётся экономическим риском того же station-day; смешивать её
  с Cycle4 attribution или считать пять exit-lanes пятью позициями нельзя.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `madrid-2026-08-14-cycle4-39c-early-capture-and-38c-false-leader`;
- `station_icao`: `LEMD`;
- `weather_regime`: extreme dry heating / late maximum;
- `information_trigger`: GREEN early persistent-value probability;
- `failure_layer`: none for entry; exit-policy selection remains experimental;
- `failure_mode`: winner concentration and false late leader38;
- `opportunity_status`: captured and executable;
- `weather_edge`: yes;
- `timing_edge`: yes;
- `execution_edge`: yes for `$1`;
- `evidence_grade`: confirmed paper, official pending;
- `repair_hypothesis`: retain early exact entry and frozen TP/runner lanes;
- `repair_test_status`: supported for entry mechanics, forward_pending for profit.

Ближайший кейс — Madrid 13 августа: YES40 был выбран заранее, но `$1` дал
только2.941 shares и strict min-order оставался partial. Широкий паттерн раннего
Madrid exact winner повторился **2/2** рассмотренных последовательных дней;
strict minimum-order-compliant — **1/2**. Однако signal family различалась:
13 августа `EARLY_FORECAST_VALUE`, 14 августа `PERSISTENT_VALUE_TOP2`. Поэтому
это не 2/2 доказательство одной формулы.

Ближайший механизм сохранения крупного движения — Tokyo14 и Qingdao14, где
TP25/50/90 и runner также нельзя складывать. Мадрид особенно поддерживает TP90/
runner: ранний TP25 зафиксировал лишь малую часть позднего переворота.

## Проверка прежнего исправления

- minimum-order enforcement: **supported**;
- exact station/date/token identity: **supported**;
- GREEN settlement authority на входе: **supported**;
- ранний exact-bucket capture: **supported широким паттерном**;
- конкретная EARLY_FORECAST_VALUE repair: **not_tested**, family другая;
- TP90/runner как устойчивая прибыльная политика: **forward_pending**;
- Cycle4 profitability: **не доказана одним winner**.

Защитные фильтры source identity, minimum order и same-generation entry
сохраняются. Поздний reprice не разрешает подгонять probability задним числом.

## Следующий честный тест

Текущую Cycle4 формулу не менять. В frozen cohort продолжить параллельные, но
неаддитивные TP25/50/90/SPLIT/HOLD lanes. После official closeouts считать:

1. одну entry group на station/date/token;
2. каждую exit policy отдельно;
3. общий капитал и PnL без крупнейшей сделки;
4. winner concentration;
5. official PnL отдельно от realized paper TP и open mark.

Success: не менее20 независимых PERSISTENT_VALUE_TOP2 station-days, положительный
after-cost official result, положительный result без крупнейшего winner и
отсутствие роста adjacent-bucket overlap. Stop/rollback: результат исчезает без
Madrid, min-order failures или source-authority violations.

## Статус

`confirmed paper capture / official pending`: Cycle4 взяла правильный YES39 по
17.14¢ и минимуму5 shares; TP receipts доказаны. Прибыльность всей модели ещё
не доказана. Live/orders/risk/Telegram не включались.
