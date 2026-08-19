# Веллингтон / NZWN — 19 августа 2026: рынок увидел 11°C раньше authority, paper купил устаревшую 10°C

## 1. Что проверяем

**Claim under test:** Polymeteo мог до финальной переоценки реалистично
открыть `YES 11°C` с положительным after-cost edge, и действующая
paper-система должна была её выбрать.

**Verdict: CONTRADICTED.** Реальная книга YES11 была исполнимой, но в двух
лучших доскачковых окнах модельная вероятность была ниже ask:
`21.50% < 25%` и `23.41% < 28%` ещё до fee. Покупка YES11 была бы
прибыльной постфактум, но не была доказанным решенческим edge тогда.

При этом найдена другая **PROVEN** проблема: после рыночного скачка
YES11 `25/28¢ → 76/78¢ → 93/96¢` adaptive paper receiver в `03:32:39Z`
купил достигнутую YES10 по `0.88496¢`, потому что settlement authority
ещё показывала max10. Запись NZWN11 имеет observation time `03:30Z`, но
коллектор впервые получил её лишь в `04:25:10Z`. Это source-lag/
ownership failure, а не доказанная упущенная прибыль YES11.

## 2. Доказательства

| Источник | Что доказывает | Класс / confidence |
|---|---|---|
| Скрин `codex-clipboard-bc89723d-e99c-4acb-b126-660f6d4d0dda.png`, 1464Ö668, mtime `2026-08-19T12:02:53Z`, SHA256 `bb2d30222b9ba0ebc94adae22cdcedb3cc45b77a7f7b1eb9ec03be21e246ec25` | UI: 11°C `99.7%`, 12°C `<1%`, хвосты `<1%`; многократные reversal и финальный скачок | Observed / high для UI; не fill и не official |
| server68 `temperature_ladder_books/books_2026-08-19.jsonl` | 111 снимков YES11; min ask25¢; exact bid/ask/depth до и после скачка | Corroborated / high |
| server68 `wu_intraday_station_observations/state.json` | exact NZWN, local date, native C; 11°C observed03:30Z, first-seen04:25:10Z, max11 PROVEN | Corroborated / high; intraday provisional |
| server68 `station_jump_transition_lifecycle_v1/state.json` | ранняя YES11 evaluation по75¢ отклонена price/minimum/cap guards | Corroborated / high |
| server68 `weather_first_adaptive_bridge_v1/state.json` | actual YES10@17¢; TP receipts; HOLD mark; `HEATING_LIMITED/current_yes` selection | Corroborated / high; overlapping policy lanes |
| server68 `adaptive_minimum_receiver_paper_v1/state.json` | actual late YES10 fill113 shares, average0.88496¢, authority receipt GREEN/max10, entered03:32:39Z | Corroborated / high; open paper position |
| server68 `operator_paper_portfolio_v1/latest.json` | отдельный experimental YES9 owner уже существовал | Corroborated / high; overlapping strategy |
| server68 `official_weather_closeouts/latest.json` | `station_day_registered_closeout_not_due` | Corroborated / high: official result pending |

Рынок: Wellington, settlement station `NZWN`, timezone `Pacific/Auckland=UTC+12`,
native `C`, nearest-integer exact buckets с хвостам `≤5` и `≥15`. Graph timezone и
cursor timestamps на скрине не показаны.

## 3. Что происходило

| UTC / Wellington | Знание о погоде тогда | Рынок YES11 | Polymeteo | Evidence |
|---|---|---|---|---|
| 18 Aug 22:28–22:34 / 19 Aug 10:28–10:34 | max10, `HEATING_LIMITED`, expected peak p50 12:00 | ранняя evaluation около75¢; minimum5 не помещался в$1 | weather-first выбирает current YES10@17¢ | Corroborated / high |
| 18 Aug 23:45 / 11:45 | max10 | YES11 ещё не финальный лидер | YES10 достигает TP25 paper lane | Corroborated / high |
| 00:10 / 12:10 | max10, phase afternoon build | YES11 bid/ask51/60¢ | альтернативные YES10 TP50/TP90 lanes закрываются по `+$1.00838` | Corroborated / high; не складывать |
| 01:20 / 13:20 | settlement max10; model P(11)=21.50%; near peak | bid/ask22/25¢; min5 стоит$1.25 | YES11 не куплена; after-cost edge отрицателен | Corroborated / high |
| 03:15–03:20 / 15:15–15:20 | max10, aviation10, `past_peak`, P(11)=23.41%, nowcast conflict | 28/32¢ → 25/28¢; $1 fill не даёт min5, exact-minimum$1.40 | рациональный no-entry: probability < ask до fee | Corroborated / high |
| 03:25 / 15:25 | retained authority всё ещё max10 | bid/ask76/78¢ | рынок уже ушёл; дешёвого edge нет | Corroborated / high |
| 03:30 / 15:30 | exact NZWN observation записана как11°C, но ещё не доставлена в Polymeteo | bid/ask93/96¢ | authority snapshot в book пока max10 | Corroborated / high; observation known later |
| 03:32:39 / 15:32:39 | source receipt GREEN/max10; новая11 ещё не first-seen | YES11 уже隩96¢; YES10 почти обнулён | adaptive receiver покупает YES10@0.88496¢,113 shares | Corroborated / high |
| 04:00 / 16:00 | aviation context впервые11°C | YES11 около96–98¢ | дешёвый вход невозможен | Corroborated / high |
| 04:25:10 / 16:25:10 | settlement collector first-seen max11; observation time03:30 | bid/ask96/98¢ | authority догнала рынок через≈60мин | Corroborated / high |
| 09:05–12:02 / 21:05–00:02 | intraday max11 PROVEN; official closeout pending | book99.7/99.8¢; UI99.7% | official settlement ещё нет | Observed + corroborated / high |

Новая11°C не может быть утечена назад в решения 01:20 и03:20. В эти
моменты система знала только max10 и модельную вероятность ниже цены.

## 4. Альтернативные объяснения

| Explanation | За | Против / gap | Что различит | Rank |
|---|---|---|---|---|
| Рынок использовал более быстрый weather source или оценил переход10→11 заранее | скачок03:25, observation11 имеет03:30, наш first-seen04:25 | какой именно source знал рынок — unknown | source-arrival timestamps у участников | 1 |
| Получасовой WU timestamp — конец интервала, а фактическая11 была известна чуть раньше | рынок опережает observed time всего на5мин | timestamp semantics не доказана | raw source metadata/report schedule | 2 |
| Тонкий стакан/одна сделка нарисовали скачок | переход резкий | retained books устойчиво держат bid93–99.7¢ и executable depth | trade tape/depth evolution | 3 |
| Скрин/UI stale | capture поздний, cursor нет | server books независимо подтверждают цены | browser clock/url | 4 |

## 5. Три преимущества

| Edge | Present? | Evidence | Failure point |
|---|---|---|---|
| Weather | **no for proven positive YES11 edge; yes only in hindsight** | model P21.5–23.4% была ниже ask25–28%;11 ещё не была known | модели не предсказали terminal11 лучше рынка |
| Timing | **no for YES11 entry; yes for diagnosing lag** | market jump03:25, observation03:30, aviation04:00, settlement first-seen04:25 | authority lag сделал reached proof слишком поздним |
| Execution | **yes mechanically; no after-cost decision edge** | exact min5 исполним за$1.25–1.40; full books retained | исполнимость не компенсирует probability below price |

## 6. Что взяли и упустили

- `YES11`: **seen and correctly filtered before move; winner missed but positive edge
  unproven**. Actual position нет, realized paper PnL `$0`.
- Weather-first `YES10@17¢`: три TP lanes — альтернативные exit policies
  одного entry. TP25 `+$0.431324`; TP50 и TP90 дают один и тот же
  receipt `+$1.008382`; их не складывать. HOLD open mark `-$1.035911`
  тоже не складывается с TP.
- Adaptive `YES10@0.88496¢`: **captured and executable but adverse/lag-vulnerable**;
 113 shares, open, latest executable mark pending. Не official loss.
- Experimental `YES9`: отдельный overlapping owner, open mark pending.
- Official settlement: pending. WU intraday max11 и UI99.7% — сильное, но
  ещё не final closeout evidence.

Hindsight counterfactual `5 YES11@25¢ → bid99.7¢` даёт примерно
`+$3.687377` after modeled fees. Это не actual PnL и не валидный
контрфакт решения, потому что available probability была ниже ask.

## 7. Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `wellington-2026-08-19-market-led-11c-lagged-authority-adverse-10c`
- `station_icao`: `NZWN`; `market_date`: `2026-08-19`
- `weather_regime`: windy maritime near/past-peak instability with late half-degree transition
- `information_trigger`: market repricing five minutes before recorded11 observation; settlement first-seen55 minutes after observation
- `failure_layer`: timing + source arrival + economic ownership
- `failure_mode`: lagged settlement authority permitted a stale reached-current YES10 paper entry after adjacent YES11 had already repriced
- `opportunity_status`: YES11 correctly filtered/no proven edge; adverse YES10 captured; execution proven
- `weather_edge`: no; `timing_edge`: no for winner, yes for lag diagnosis; `execution_edge`: yes mechanically
- `evidence_grade`: partial terminal / corroborated causal runtime
- `repair_hypothesis`: separate forward-only `market_ahead_of_authority` shadow conflict; do not let price select11, but pause a new stale-current entry until a fresher exact/aviation receipt resolves the conflict
- `repair_test_status`: `forward_pending`

Ближайшие controls по механизму:

- Wellington14: winner13 был captured; полезный counterexample.
- Wellington15: exact-next13 был исполним, но upper14/15 получили
  actual exposure.
- Wellington18: правильная12 отклонена fixed-$1/minimum, затем
  открыта верхняя13.
- Shenzhen19: source-to-market lag и adverse opposite-side position; но там valid
  reached row была ещё и ошибочно инвалидирована.

В Wellington14/15/18/19 cohort winner не получил actual paper owner в `3/4`
днях (15,18,19); это recurrence ownership/selection outcome, но не единый
механизм и не base rate. Узкий `market-led jump → stale-current entry`
пока имеет `1/1` reviewed comparable case и должен считаться новой гипотезой.

## 8. Проверка прежних исправлений

- Weather-first adaptive bridge: **supported for execution**, он причинно
  выбрал current10 при `HEATING_LIMITED` и создал executable fill/TP.
  Это не доказывает terminal selection или official profit.
- Adaptive minimum: **supported mechanically, weakened economically**. Он исполнил
  113 shares в cap, но открыл stale-current10 после рыночного переворота.
- Source/station identity guards: **supported**; station/date/unit верны. Проблема
  arrival lag, а не identity mismatch.
- Shenzhen row-quarantine/exact-NO repair: **not_tested**. Runtime boundary
  `2026-08-19T08:41:44Z` была после этого NZWN move и не покрывает
  adaptive reached-YES receiver.
- City Passport v2: read-only; не должен и не мог изменить это решение.

Safeguard, который нужно сохранить: цена не выбирает верхнюю
корзину. Резкий YES11 spike может только поставить stale-current
вход на паузу, но не создать YES11 без weather proof.

## 9. Следующий честный тест

Отдельная forward-only shadow гипотеза, не изменение current cohort:

1. Фиксировать `market_ahead_of_authority`, когда adjacent bucket резко
   переоценился, а exact-station receipt старше следующего expected
   report interval.
2. Shadow не выбирает adjacent basket по цене. Он только сравнивает
   actual stale-current admission с disciplined pause до fresher station/aviation proof.
3. Все receipts хранят source observed, collector first-seen, paired book,
   minimum shares, fee и economic owner.
4. Cohort: минимум20 independent station-days с market jump и authority lag.
   Metrics: adverse stale-current entry rate, missed valid current entries, lag distribution,
   official after-cost result без largest winner.
5. Stop/rollback: shadow pause блокирует valid reached-current entry без свежего
   source conflict, цена начинает выбирать basket, или identity/date/unit guard ослаблен.

## 10. Статус

`confirmed` для books, paper actions и lag clocks; `partial` для terminal outcome,
потому что official closeout pending. Claim о positive pre-move YES11 decision edge
`CONTRADICTED`. Узкая stale-current repair hypothesis `forward_pending`.

Live trading, orders, risk, Telegram, sizing и действующие thresholds не менялись.
