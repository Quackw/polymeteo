# Чэнду / ZUUU — 2026-08-12, пропуск 38°C и fast-source overshoot в 39°C

## Что проверяем

**Утверждение:** Polymeteo мог причинно и реалистично купить `YES 38°C` не
дороже `24¢` до поздней вертикальной переоценки рынка.

**Вердикт: CONTRADICTED для положительного model-based входа в дешёвом окне;
PARTIAL для физического исхода.** В `06:10Z` книга действительно давала
`YES 38°C` примерно `20/24¢`, но причинная run-matched вероятность была лишь
`22.712239%`. При $1 это уже отрицательный expected payout до комиссии, а
биржевой минимум 5 shares требовал не меньше `$1.20` book cost. Когда модель
подняла `P(38)` до `39.99%`, ask уже была `88¢`. Позиции 38°C нет.

При этом система допустила противоположную ошибку: после fast-source max38
она поставила `P(39)=41.347082% > P(38)=35.697143%` и открыла `YES 39°C` по
средней ask `9.9¢`. Скрин показывает `38°C 99.9%`, а exact WU open-day history
подтверждает observed max38, но официальный closeout пока `NO_EVIDENCE`.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| `codex-clipboard-c55a179c-34af-4247-8ea6-759993d4aa0d.png` | `38°C 99.9%`, остальные видимые корзины `<1%`; поздний переход 38 примерно из зоны 25–35% к 90–100% | Observed / high; не доказывает fill или settlement |
| Screenshot metadata | Capture `2026-08-12T10:44:47Z`, SHA-256 `3c862f70...e65` | Observed / high |
| `outputs/weather_reprice_strategy_lab_v1/state.json` на server68 | 173 evaluations; exact-token книги, вероятности, реальные paper entries и marks | Corroborated / high |
| `outputs/wu_intraday_station_observations/latest.json` | Exact identity ZUUU; hourly max38; observation и first-seen clocks | Corroborated / high; open day provisional |
| `outputs/official_weather_closeouts/latest.json` | `ZUUU|2026-08-12 status=NO_EVIDENCE` | Corroborated / high |
| `journalctl -u weather-reprice-strategy-lab-v1.service` | В решающем окне 04:38–07:15Z лаборатория регулярно запускалась; это не простой timer | Corroborated / high |

Шкала времени Polymarket на скрине не установлена. Видимая линия используется
только качественно; точные решения восстановлены по receipt-timed books.

## Что происходило

| UTC / Чэнду | Что было известно тогда | Рынок | Действие Polymeteo |
|---|---|---|---|
| 00:50 / 08:50 | running max27; `P(38)=2.5844%` | YES38 `14/17¢` | Правильный no-entry: цена намного выше модели |
| 02:15 / 10:15 | exact collector получает observation30 | — | Прогрев продолжается, но 38 ещё не поддержан |
| 03:10 / 11:10 | exact collector получает observation32 | — | Новая ступень причинно известна |
| 04:30 / 12:30 | exact collector получает observation35 | — | Exact high-water35 |
| **06:10 / 14:10** | operational max36; model mean34.564; `P(36)=23.03%`, `P(37)=36.88%`, **`P(38)=22.71%`**, `P(39)=11.18%`; `EXPECTED_PEAK_WINDOW`, `HEATING_LIMITED` | **YES38 `20/24¢`; $1 даёт 4.17 shares < min5** | 38 не входит в top2 и имеет отрицательный EV ещё до fees; no-entry разумен относительно тогдашней модели |
| 06:15 / 14:15 | та же probability surface | YES36 `12/18¢`, YES37 `47/52¢`, YES38 `25/31¢` | `PERSISTENT_VALUE_TOP2` открывает YES36, но не38 |
| 06:20 / 14:20 | exact receipt подтверждает max36 | YES38 около `32/33¢` | `PRICE_RECHECK_REACHED` открывает ещё один YES36; 38 остаётся без edge |
| 07:03 / 15:03 | jump logic наконец оценивает 38; `P(38)=39.9878%` | YES38 avg ask `88¢` | `HEATING_MOMENTUM` и `MODEL_REVISION` отклонены: цена, min-size и after-cost EV |
| **07:08–07:10 / 15:08–15:10** | fast source показывает max38; exact high-water ещё36; `P(38)=35.70%`, **`P(39)=41.35%`** | YES38 `87/91¢`; YES39 `7.1/9.9¢` | **`PRICE_RECHECK_MODAL_NEXT` открывает YES39 по9.9¢**; это upper overshoot |
| 07:55 / 15:55 | collector впервые получает exact observation38 с observation clock07:00 | рынок уже около95% | Причинное exact-подтверждение приходит слишком поздно для дешёвого входа |
| 10:44 / 18:44 | пользователь делает скрин | 38°C displayed99.9% | Рыночное подтверждение; не official settlement |

Exact open-day sequence: `26°C@00Z → 27@01Z → 30@02Z → 32@03Z →
35@04–05Z → 36@06Z → 38@07–08Z → 37@09–10Z`. Observation38 была
получена только через 55 минут. Это важно для источников, но не превращает
ранний отрицательный model EV в допустимую сделку.

## Альтернативные объяснения

1. **Run-matched распределение слишком медленно подняло 38, а после fast max38
   перескочило на 39.** Лучшее объяснение: сохранены точные surfaces и реальные
   соседние книги; сначала 38 ниже цены, затем 39 становится modal.
2. **Задержка exact settlement-source скрыла 38.** Реальный усилитель: exact
   first-seen запоздал на 55 минут. Но fast max38 появился в07:08, когда ask38
   уже91¢; одна только ускоренная exact receipt не доказывает дешёвый fill.
3. **Слишком строгий min-order/fee фильтр лишил нас победителя.** Опровергнуто
   в окне24¢: `P(38)<ask38` ещё до fees. Ослабление исполнения добавило бы
   отрицательную по модели сделку.
4. **Тонкий рынок нарисовал ложную вертикаль.** Ослабляется receipt-timed
   two-sided books и дальнейшей устойчивой ценой; крупный размер всё равно не
   доказан.
5. **38°C уже официальный winner.** Пока нет: graph99.9 и open-day max38
   сильны, но официальный closeout остаётся NO_EVIDENCE.

## Три преимущества

| Преимущество | Статус | Доказательство | Failure point |
|---|---|---|---|
| Weather edge | **no для38** | в дешёвом окне P38=22.71% против ask24%; после fast38 modal стал39 | probability calibration / remaining-heat transition |
| Timing edge | **no** | useful P38 появилась при ask88; exact38 receipt при рынке около95 | late source receipt plus late probability response |
| Execution edge | **no для допустимого38** | книга24¢ была видна, но отрицательна до fees и $1 ниже min5 | не стакан, а отсутствие положительного causal EV |

## Что взяли и упустили

### Упущено

- `YES38`: **missed by logic/calibration**, а не execution filter.
- Теоретический displayed move велик, но ранний model-approved fill не
  доказан. Нельзя считать покупку24¢ правильной только потому, что известен
  финальный график.

### Что реально открыла лаборатория

На ZUUU/Aug12 есть 37 policy positions, но это лишь **8 уникальных entry
groups**; пять exit policies одного входа нельзя складывать как пять сделок.

- YES≤32 по0.5¢: current mark около `-$0.670`.
- YES33 по1.2607¢: current mark около `-$0.823`.
- YES35 по9.1324¢: current mark около `-$0.533`.
- YES36 по18.18¢: current mark около `-$1.036`; был небольшой max exit.
- YES36 по8¢: current mark около `-$1.034`; max exit около `+$0.148`.
- **YES39 по9.9¢:** current mark около `-$1.016`; max exit лишь `+$0.043`.

Эти marks не official PnL. Но они показывают, что проблема station-day — не
недостаток количества входов, а неверное распределение капитала по соседним
корзинам.

## Ограниченные контрфакты

| Сценарий | Разрешённая информация | Решение | Результат / валидность |
|---|---|---|---|
| Фактический | Тогдашние probabilities/books | Не брать38; купить соседние36/39 | PROVEN paper; неблагоприятные marks |
| Купить38 по24¢ | Только snapshot06:10 | 5 shares стоят$1.20; expected payout `$1.1356` до fee | Отрицательный causal EV; hindsight-only как прибыльная идея |
| Adaptive minimum | Те же данные | Не брать38, потому что min-size не исправляет отрицательный EV | Правильный safeguard |
| Fast/exact quarantine | Fast max38, exact max36 | Не открывать modal-next39 до независимого подтверждения | Valid forward hypothesis; мог бы избежать текущего mark около−$1.016 |
| Ждать exact38 | First-seen07:55 | No-entry при цене около95¢ | Правильный disciplined no-trade |

## Связь с прошлыми случаями

Ближайший и главный контроль:

- [`CHENGDU_2026-08-11_MIN_ORDER_SOURCE_CONFLICT_35C.md`](CHENGDU_2026-08-11_MIN_ORDER_SOURCE_CONFLICT_35C.md):
  winner35 был распознан заранее (`P=39.22%`), но fixed-$1 не прошёл min5;
  затем fast-only max36 породил ошибочную upper36 position.

В двух последних детально восстановленных ZUUU station-days (`Aug11–12`)
fast-source advance при отстающем exact-source сопровождался ошибочным входом
на ещё одну верхнюю ступень: **2/2 comparable cases**. Однако ошибка winner
selection различается: Aug11 winner35 был оценён хорошо, Aug12 winner38 был
недооценён до дорогой цены. Поэтому это повтор source-reconciliation failure,
но ещё не единое доказательство city-wide calibration rule. Старый Jul24
Chengdu остаётся incomplete и в знаменатель не включён.

Learning fingerprint:

- `case_id`: `chengdu-2026-08-12-missed-38c-fast-upper-overshoot-39c`
- `station_icao`: `ZUUU`
- `market_date`: `2026-08-12`
- `weather_regime`: accelerated humid heating / two-degree jump / late peak
- `information_trigger`: exact36 then fast38 while exact receipt lagged
- `failure_layer`: weather reasoning + timing + source reconciliation
- `failure_mode`: winner38 underweighted before reprice; modal probability overshot to39 after fast38
- `opportunity_status`: missed by logic/calibration for38; adverse39 captured
- `weather_edge`: no for38
- `timing_edge`: no
- `execution_edge`: no approved38 edge; yes book visibility
- `evidence_grade`: confirmed paper and books / official outcome pending
- `repair_hypothesis`: fast/exact advance quarantine plus current-max-conditioned remaining-heat calibration
- `repair_test_status`: supported for source-conflict hypothesis; calibration forward_pending

## Проверка прежнего исправления

- Run-matched probabilities и exact books работали и были same-generation;
  timer лаборатории регулярно запускался. Это не identity/unit/runtime outage.
- Adaptive-minimum гипотеза из Aug11 **не должна** была открывать38: даже
  minimum-valid size имел отрицательный EV. Safeguard min-size/fee сохранить.
- Fast-vs-exact quarantine из Aug11 ещё не была production-enforced. Aug12
  поддерживает гипотезу второй раз: exact36 + fast38 позволили купить39.
- Jump observer увидел38 только после того, как рынок переоценился. Его нельзя
  считать ремонтом probability selection.

## Следующий честный тест

Не менять production threshold по одному displayed winner. В отдельном shadow:

1. `FAST_EXACT_MODAL_OVERSHOOT_V1`: когда fast max выше exact high-water,
   запрещать только новую денежную `modal-next` ступень **выше fast max** до
   второго независимого same-station подтверждения или exact catch-up.
   Reached bucket продолжать наблюдать; live/order authority не добавлять.
2. `CURRENT_MAX_REMAINING_HEAT_V1`: калибровать `P(max+k)` по station, local
   time, текущему max, скорости последних двух ступеней и observation→receipt
   lag, а не только по общей run signature.
3. Cohort: минимум 20 независимых station-days, отдельно ZUUU и pooled China.
   Метрики: official after-cost PnL, Brier/log loss exact buckets, missed winner
   rate, upper-overshoot rate, результат без крупнейшей сделки.
4. Stop/rollback: карантин пропускает доказанные reached-bucket winners или
   калибровка ухудшает proper score/official PnL против frozen baseline.

## Статус

`missed by logic/calibration / adverse upper entry captured / displayed38 and
exact open-day max38 / official settlement pending / source-conflict hypothesis
supported / no production strategy change`.
