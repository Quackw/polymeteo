# Гуанчжоу / ZGGG — 2026-08-18, правильная 34°C была исполнима ровно minimum-ордером, но система осталась на 33°C и верхних 35/36°C

## Что проверяем

**Утверждение:** до финального движения рынка Polymeteo имел причинный и
биржево исполнимый шанс купить `YES 34°C`, но действующий переход от
наблюдения к paper-позиции его не использовал.

**Вердикт: PROVEN для существования timestamped exact-minimum возможности;
PARTIAL для модельного выбора 34°C в самой ранней точке.** В `02:28:23Z`,
когда operational max был `32°C`, сохранённый стакан `YES34` давал
`bid 30¢ / ask 35¢`, достаточную глубину и minimum `5 shares`: principal
ровно minimum-ордера составлял `$1.75`. Это было до наблюдения `34°C` около
`05:11Z` и до позднего движения к отображаемым `99.9%`.

При max `33°C` lifecycle позднее снова оценил уже exact-next `YES34` примерно
по `28¢` (`bid 27¢`), но отклонил его по fixed `$1`, minimum и price-cap
контрактам. Фактической позиции `YES34` нет. Вместо неё managed lifecycle
держал `YES33` по `13.333¢`, а broad observer после достижения34 открыл
верхнюю `YES36` по `14¢`. Это повторяет найденный17 августа разрыв
`правильная корзина видна → minimum чуть выше $1 → winner position отсутствует`.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-8688…png`, SHA256 `e3821ba8…` | 34°C отображается99.9%; до позднего роста линия в основном была около25–35%, кратко падала ниже20% | Observed / high для UI |
| Скрин `codex-clipboard-e51b…png`, SHA256 `7776b1aa…` | 35°C поднималась примерно до55%, затем упала ниже1%; верхняя строка34 показывает100% | Observed / high для UI |
| server68 station-jump forward state | при max32 `YES34 bid/ask30/35¢`, глубокий ask, min5; observation-only | Corroborated / high |
| server68 transition lifecycle state | при max33 `YES34 bid27¢`, evaluation ask/VWAP около28¢; rejected по minimum/fixed-$1/cap | Corroborated / high |
| тот же lifecycle | actual `YES33` entry13.333¢; candidate reached; последний full-exit bid7¢, open mark `-$0.54274`; TP25 не достигнут | Corroborated / high |
| station-jump state после max34 | `YES36` paper по14¢ при bid11¢; `YES35` ранее наблюдалась около48–50¢, позиции нет | Corroborated / high |
| official closeout passport `11:08:08Z` | official max/winner отсутствуют, day not due, `NO_EVIDENCE` | Corroborated / high |

Файловые capture-proxy времена: `11:15:36Z` и `11:15:59Z`; локально
`19:15 Asia/Shanghai`. Часовой пояс шкалы Polymarket неизвестен.

## Что происходило

| UTC / Guangzhou | Что было известно тогда | Корзина и книга | Действие | Класс |
|---|---|---|---|---|
| 02:28 / 10:28 | operational max32; фаза `BEFORE_EXPECTED_WINDOW`, p50 пика14:30 local | YES34 bid30/ask35¢, min5=`$1.75`, глубокая ask liquidity | правильная будущая корзина сохранена только observation-only; managed entry создана в YES33 по13.333¢ | causal / confirmed |
| 03:51–03:52 / 11:51–11:52 | station достигает33 | YES33 достигнута; YES35 около49/50¢ | YES35 observation-only, не paper fill | causal / confirmed |
| около03:48–05:11 / 11:48–13:11 | max33, затем heating continues к34 | exact-next YES34 evaluation около28¢, bid27¢; min5 principal около`$1.40` | rejected: fixed `$1`, minimum, cap и source-execution contract | causal / confirmed, full later ladder partial |
| 05:11–05:13 / 13:11–13:13 | station достигает34, всё ещё `HEATING_CONTINUES` | YES34 уже bid35/ask44¢ | winner paper-position по-прежнему отсутствует | causal / confirmed |
| 05:13 / 13:13 | max34 | YES36 bid11/ask14¢ | broad paper observer открывает верхнюю36 | causal / confirmed |
| 11:15 / 19:15 | рынок отображает34 почти100% | 35°C уже ниже1% после видимого пика около55% | official settlement ещё pending | observed / UI only |

## Был ли выгоден видимый пик 35°C

**UNPROVEN как торговая возможность и не является главным пропуском.** До
движения сохранённая `YES35` стоила примерно `48–50¢`, а скрин показывает
максимум порядка `55%`. Без timestamped sell bid и полной глубины нельзя
доказать выход; spread и fee могли съесть весь прирост. Поэтому `50→55` нельзя
записывать в realized TP или missed profit.

## Три преимущества

| Edge | Наличие | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **PARTIAL ранний; stronger exact-next later** | max32 + продолжающийся нагрев делали34 правдоподобной +2; при max33 она стала exact-next | ранняя точка не доказывает, что именно34 уже должна была быть выбрана |
| Timing | **yes, PROVEN** | стакан34 сохранён примерно за2ч43м до первого известного print34 | график без точного курсора не даёт рыночное время каждого изгиба |
| Execution | **yes для exact minimum; no для fixed $1** | ask35¢ с глубиной, min5 principal$1.75 | это counterfactual paper, не фактическая позиция |

## Что взяли и упустили

- `YES34`: **seen, exact-minimum executable, but not bridged to paper**.
- `YES33`: фактическая managed paper-позиция по13.333¢; корзина была
  достигнута, но executable TP25 не доказан; последний подтверждённый open
  mark `-$0.54274`, не realized loss.
- `YES35`: видимый всплеск был замечен, но прибыльное исполнение **UNPROVEN**.
- `YES36`: broad paper entry после max34; отдельная upper-tail ветка и не
  складывается с YES33/34 как независимая прибыль.
- Official settlement: pending. Realized paper TP: `$0`. Live/orders/risk:
  выключены.

## Повторяемость и прежние ремонты

Learning fingerprint:

- `case_id`: `guangzhou-2026-08-18-missed-34c-minimum-upper-35c-36c`
- `station_icao`: `ZGGG`
- `market_date`: `2026-08-18`
- `failure_layer`: execution bridge / sizing / reached-current re-evaluation
- `failure_mode`: correct basket retained as observation while fixed-$1 paper
  went to adjacent reached bucket and later upper tail
- `opportunity_status`: correct winner candidate seen and minimum-executable;
  actual winner position absent
- `repair_hypothesis`: `WEATHER_FIRST_ADAPTIVE_MINIMUM_BRIDGE_V1` plus
  reached-current re-evaluation before upper branch
- `repair_test_status`: `forward_pending`; this historical receipt cannot prove
  a newer activation-boundary repair

Это **второй подряд ZGGG station-day (17–18 августа)**, где отображаемая
победившая34 была сохранена заранее, но winner position отсутствовала из-за
границы fixed `$1`/minimum. 17 августа top-up был совсем мал (`$1.0392`
gross), 18 августа требовалось заметно больше (`$1.40–1.75`). Поэтому общий
дефект повторяется, но допустимый capital cap нельзя расширять задним числом
только потому, что оба исхода позже оказались34.

Adaptive-minimum механизм как идея поддержан, но текущий historical receipt
не был превращён им в позицию. Это coverage/bridge gap, а не основание снять
settlement, identity, depth или causal-weather guards. Новые fast-heating и
weather-first activation boundaries этим старым случаем не тестируются.

## Следующий честный тест

1. Не менять Cycle6 и старую когорту задним числом.
2. Forward-only принимать exact-minimum paper sizing только после того, как
   weather scenario выбрал корзину; дешёвая цена сама по себе не сигнал.
3. Сохранять две ветки: fixed `$1` baseline и adaptive min5 с явным capital.
4. После достижения текущей корзины сначала re-evaluate `reached/current`, и
   только затем разрешать `+1/+2 upper`.
5. Требовать authority, identity, freshness, full ladder, fee и `$1/min5`
   VWAP; market и limit считать отдельно.
6. Решение после минимум20 независимых station-days: official after-cost PnL,
   capital, результат без крупнейшего winner и winner concentration.

## Статус

`PROVEN early exact-minimum YES34 opportunity / PARTIAL early basket-selection edge / actual YES34 absent / actual YES33 open mark negative / YES35 profitable exit UNPROVEN / official pending / forward-only repair`.
