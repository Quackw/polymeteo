# Ухань / ZHHH — 2026-08-17, исполнимые 9¢ на YES34 без доказанного causal edge

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить `YES 34°C` по 9¢
до рывка рынка.

**Вердикт: CONTRADICTED для полного утверждения.** Исполнимость доказана, но
причинный weather edge в дешёвом окне отсутствовал: probability proxy давал
`7.291%` против ask `9%` до fees, состояние было `STALLING / past_peak`, а
источники имели `nowcast/TAF` conflicts. После station print 34°C цена уже была
96¢. Поэтому результат 34°C благоприятен, но раннее решение no-trade было
разумным по доступной информации.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин, SHA256 `1048a383…` | UI показывает 34°C 99.9%; линия падала примерно к7–10%, затем выросла к100% | Observed / high для UI |
| server68 temperature ladder | `06:15:50Z`: bid/ask7/9¢, $1 полностью исполним по9¢, ask size26.53 | Corroborated / high |
| тот же causal book | P34=`7.291%`; current32, retained max33, `STALLING`, `past_peak`, source grade D/conflicts | Corroborated / high |
| WU intraday settlement observations | provisional ZHHH print34 в07:00Z, first seen07:10:06Z | Corroborated / high |
| station jump observer | jump33→34 observed07:09:35Z; YES34 ask96¢, min-order block | Corroborated / high |
| Cycle6 transition/rotation/lag | ZHHH/17 Aug entries отсутствуют | Corroborated / high |
| official payout | exact official token payout пока отсутствует | NO_EVIDENCE |

Capture screenshot mtime `2026-08-17T13:03:26Z`; station timezone
`Asia/Shanghai`; графическая timezone неизвестна.

## Что происходило

| UTC / Wuhan | Что было известно | YES34 | Действие системы |
|---|---|---|---|
| 00:00 / 08:00 | retained max28; model P34 9.17%, forecasts mostly against | bid/ask25/29¢ | no entry; $1 меньше minimum5 shares и отрицательный model edge |
| 02:09 / 10:09 | max32, `HEATING_LIMITED` | bid/ask30/37¢ | +2 basket увидена, observation-only по minimum order |
| 02:51 / 10:51 | max33 | bid/ask39/42¢ | 34 как +1/terminal увидена, minimum-order block; broad observer купил YES35 |
| 06:15 / 14:15 | current32, retained max33, `STALLING/past_peak`, conflicts | bid/ask7/9¢; $1 fill proven | свежего jump нет; P34 7.291% ниже цены, causal no-trade |
| 07:00–07:10 / 15:00–15:10 | provisional settlement station печатает34 | рынок резко переоценивается | полезная информация приходит после дешёвого окна |
| 07:15 / 15:15 | jump33→34 подтверждён | YES34 bid/ask93/96¢ | winner entry заблокирован; observer открывает NO34, YES35, YES36 |
| 13:03 / 21:03 | скрин | UI34 99.9% | official payout pending |

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|
| Рынок недооценил поздний reheat до34 | реальный ask9¢, затем station print34 | causal model/source state говорил против | 2 |
| Поздний 34 был непредсказуемым sparse station jump | 31/32 observations перед прямым34; source conflicts | retained max33 уже существовал | 1 |
| График показывает неисполняемое дно | UI alone недостаточен | книга доказывает $1 fill по9¢ | 3, отвергнуто |

## Три преимущества

| Edge | Наличие | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | no | P34 7.291% < ask9%, stalling/past_peak/conflicts | поздний reheat не был доказан |
| Timing | no | station34 first seen после дешёвого окна | market repriced до actionable receipt |
| Execution | yes | $1 VWAP9¢, 11.11 shares, minimum met | selector правильно не создавал entry без edge |

## Что взяли и упустили

- YES34 winner фактически не куплен.
- Это не подтверждённый пропуск прибыли: дешёвое окно исполнимо, но по
  информации того времени было отрицательным after-cost решением.
- Broad observer имел lower-basket paper positions и позже открыл `NO34`,
  `YES35`, `YES36`; они не складываются и не являются Cycle6 PnL.
- Official settlement и realized paper TP отсутствуют.

## Связь с прошлыми случаями

Ближайший механизм — Beijing 17 Aug reheat/step-skip, но Ухань является
контрпримером для слепого правила «покупать дешёвый terminal после cooling»:
там reheat к прежнему max давал частичный causal аргумент, здесь модель и
source state явно говорили против. В узкой когорте этих двух reviewed
late-reheat terminal cases `1/2` имеет partial weather edge, `1/2` — нет.

Learning fingerprint:

- `case_id`: `wuhan-2026-08-17-executable-34c-hindsight-reheat`
- `station_icao`: `ZHHH`
- `weather_regime`: heating, stall/cooling, sparse late jump
- `information_trigger`: provisional settlement-station print34
- `failure_layer`: none for strict selector; adverse broad shadow eligibility
- `failure_mode`: executable outcome visible only with hindsight; late current-NO/upper entries
- `opportunity_status`: seen and correctly filtered / winner missed in outcome only
- `weather_edge`: no
- `timing_edge`: no
- `execution_edge`: yes
- `evidence_grade`: confirmed process; official pending
- `repair_hypothesis`: `REHEAT_TERMINAL_VALUE_BRIDGE_V1` must require positive fresh edge
- `repair_test_status`: `weakened`

## Проверка прежнего исправления

- Minimum-order защита правильно заблокировала $1 по29–42¢, но в окне9¢
  minimum уже не мешал.
- Settlement/station identity и causal book capture сработали.
- Предлагаемый reheat bridge нельзя активировать только по дешёвой цене:
  этот случай ослабляет такую версию и подтверждает необходимость fresh
  probability edge и source-quality guard.

## Следующий честный тест

Оставить `REHEAT_TERMINAL_VALUE_BRIDGE_V1` shadow-only и требовать одновременно:
fresh settlement-aligned reheat, positive probability-vs-VWAP after costs,
приемлемое source quality и causal book. Считать минимум 20 независимых
station-days; stop, если прибыль создаётся только hindsight jumps или одним
winner. Никаких изменений Cycle6 по этому кейсу.

## Статус

`CONTRADICTED causal+executable claim / PROVEN execution / correct causal no-trade / official pending`.
