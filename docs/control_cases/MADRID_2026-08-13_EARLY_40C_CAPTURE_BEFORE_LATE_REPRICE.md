# Мадрид / LEMD — 2026-08-13, ранний paper-захват 40°C до поздней переоценки

## Что проверяем

**Утверждение:** Polymeteo выбрал `YES 40°C` до показанного на скрине
вертикального движения к 99.6% и сохранил причинный paper-вход.

**Вердикт: PROVEN для paper-выбора и timing; PARTIAL для реальной
исполнимости и итоговой прибыли.** Экспериментальный контур
`EARLY_FORECAST_VALUE` открыл `YES 40°C` 13 августа в 08:26 UTC
(10:26 Madrid) по средней цене 34¢. Это произошло примерно за семь часов до
первого сохранённого наблюдения LEMD 40°C. Свежий исполнимый bid 99.2¢ даёт
бумажный quick-exit mark `+$1.8835` на затраченные `$1.033`, но позиция не
закрыта и официальный settlement ещё не наступил.

Это хороший положительный контроль выбора правильной корзины заранее, но не
доказательство готовой прибыльной стратегии. Вход был экспериментальным,
имел только 2.941 shares, а ранний receipt не сохраняет достаточного
доказательства соответствия текущему minimum order 5 shares. Live, orders,
risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-0ee8b4b0-ce86-4652-83df-1346994d1048.png`, SHA256 `c2aea8be…` | UI показывает 40°C 99.6%; до финального движения лидер долго торговался примерно в диапазоне 20–35% | Observed / high для UI, не fill и не official result |
| Метаданные PNG | Capture `2026-08-13T16:57:35Z`, около18:57 Europe/Madrid | Observed / high |
| server68 `operator_paper_portfolio_v1/journal.jsonl` | `YES40` открыт 08:26:35Z стратегией EARLY_FORECAST_VALUE | Corroborated / high |
| server68 `operator_paper_portfolio_v1/state.json` | Entry ask34¢, fee3.3¢, total `$1.033`, 2.941 shares; fresh bid99.2¢, quick mark `+$1.8835` | Corroborated / high |
| server68 missed-opportunity ledger | На решении P40=`42.152948%`, ожидаемый hold PnL after entry costs `+$0.20679`; exact paper entry labelled executable | Corroborated / high для paper contract |
| server68 WU settlement observations | LEMD exact identity; 40°C observed15:30Z и first seen collector16:35:09Z | Corroborated / high |
| server68 source authority / architecture observer | Поздно authorized=operational=40, source GREEN; новый reached receiver уже видел насыщенную/ограниченную цену | Corroborated / high |

Точное время каждой точки UI-графика неизвестно: курсор и timezone графика
не показаны. Поэтому визуальная линия не используется как исторический стакан.

## Что происходило

Часовой пояс станции: `Europe/Madrid` (UTC+2). Settlement station: `LEMD`,
нативная единица Celsius, корзины exact degree.

| UTC / Madrid | Что было известно | Рынок / действие | Вывод |
|---|---|---|---|
| 08:26 / 10:26 | Run-matched calibration, sample24; P40=42.15% | Experimental `YES40`, avg ask34¢, fee3.3¢, total `$1.033` | Правильная будущая корзина выбрана заранее, не задним числом |
| 14:00 / 16:00 | LEMD впервые сохраняет39°C | Рынок ещё не получил физического print40 из нашего settlement feed | Weather edge пока прогнозный |
| 15:21 / 17:21 | Архитектурный observer оценивает P40≈57.28% | ask≈23¢, но fixed `$1` ниже min-order; адаптивный контур ещё не открыл позицию | Отдельное потенциальное окно, но реальный fill не доказан |
| 15:30 / 17:30 | Settlement observation впервые достигает40°C | Физический максимум40 теперь существует в источнике | Это позже раннего входа на7ч03м |
| 15:41 / 17:41 | Периодический observer уже видит новую фазу | ask≈99¢, after-cost edge отрицателен | Новый reached receiver опоздал к вертикальному движению |
| 16:35 / 18:35 | Collector first-seen max40, authority GREEN | YES40 уже около99.9¢ | Settlement-защита верна, но не является причиной раннего входа |
| 16:57 / 18:57 | Скрин | 40°C displayed99.6% | UI подтверждает движение, но official pending |
| 17:20 / 19:20 | Fresh executable book | bid99.2¢; quick paper mark `+$1.8835` | Прибыль пока нереализованная |

## Альтернативные объяснения

1. **Случайное попадание раннего прогноза.** Пока это не отвергнуто: один
   выигрышный station-day не доказывает устойчивость EARLY_FORECAST_VALUE.
2. **Рынок сам уже оценивал40 примерно в34%.** Верно; преимущество было не
   в угадывании невероятной копеечной корзины, а в том, что модель дала42.15%
   против ask34¢ и сохранила позицию до repricing.
3. **Поздний receiver тоже мог купить40.** Частично: в15:21 observer видел
   ask23¢, но fixed `$1` не проходил minimum size; после физического print40
   сохранённые asks быстро стали97–99.9¢ и edge исчез.
4. **Подмена станции или единицы.** Отвергнута: LEMD, Europe/Madrid, Celsius и
   exact40 token совпадают; late authority GREEN без source conflict.

## Три преимущества

| Преимущество | Статус | Объяснение |
|---|---|---|
| Weather edge | **YES, paper-forward** | P40=42.15% против ask34¢ до физического40; run-matched sample24 |
| Timing edge | **YES** | Вход сохранён примерно за7ч до first40 observation и за8.5ч до скрина |
| Execution edge | **PARTIAL** | Paper book/fee/mark сохранены, но 2.941 shares ниже текущего min5; строгая реальная minimum-order исполнимость раннего `$1` не доказана |

## Что взяли и что мешает считать результат готовым

- `YES40`: **captured in experimental paper**, entry total `$1.033`, fresh
  quick-exit mark `+$1.8835`; official settlement и realized exit pending.
- `YES38` и `YES41`: отдельные экспериментальные позиции того же station-day;
  их нельзя складывать с40 как независимые стратегии или независимый PnL.
- Reached receiver40: обнаружил правильную корзину позднее, но не открыл новый
  after-cost-positive min-size вход.
- Реального ордера не было. Это исследовательская бумажная позиция.

## Связь с прошлыми случаями

1. [`TEL_AVIV_2026-08-13_PERSISTENT_VALUE_34C_TEN_MINUTE_FLIP.md`](TEL_AVIV_2026-08-13_PERSISTENT_VALUE_34C_TEN_MINUTE_FLIP.md): другой положительный контроль — правильный exact bucket куплен до физического print.
2. [`JEDDAH_2026-08-13_39C_EARLY_CAPTURE_AND_ADJACENT_OVERLAP.md`](JEDDAH_2026-08-13_39C_EARLY_CAPTURE_AND_ADJACENT_OVERLAP.md): ранний exact capture с большой поздней переоценкой и тем же риском соседних exposures.
3. [`AMSTERDAM_2026-08-13_MISSED_33C_LATE_SETTLEMENT_RECEIPT.md`](AMSTERDAM_2026-08-13_MISSED_33C_LATE_SETTLEMENT_RECEIPT.md): отрицательный timing-контроль — правильный bucket не куплен, receipt пришёл при ask≈99.8¢.
4. [`LONDON_2026-08-13_MISSED_34C_TOP2_36C_AND_SOURCE_CONFLICT.md`](LONDON_2026-08-13_MISSED_34C_TOP2_36C_AND_SOURCE_CONFLICT.md): central bucket пропущен, upper bucket куплен. Madrid показывает, что ранний ranking способен выбрать central winner, но пока не стабильно.

Madrid усиливает гипотезу, что EARLY_FORECAST_VALUE иногда даёт настоящий
timing edge. Одновременно он усиливает требование station-day netting: без него
40,38,41 и разные exit-policy выглядят как несколько независимых идей.

## Следующий честный тест

Никаких изменений формулы по одному выигрышу. Для следующего чистого цикла:

1. Собрать минимум20 независимых EARLY_FORECAST_VALUE station-days и считать
   официальный PnL по одной frozen позиции на station-day.
2. Отдельно считать `$1 fixed` и `minimum-order adaptive`; случай, где fixed
   stake даёт меньше exchange minimum shares, не называть live-executable.
3. Для каждого winner сохранять результат без крупнейшей сделки, чтобы Madrid/
   Jeddah не маскировали средний проигрыш остальных городов.
4. Сравнивать ранний прогноз с reached receiver и market-only baseline на одной
   activation boundary; не выбирать победившую линию задним числом.
5. Stop/rollback: отрицательный official PnL after costs, результат держится на
   одном winner или рост соседних противоположных exposures.

## Learning fingerprint

- `case_id`: `madrid-2026-08-13-early-40c-capture-before-late-reprice`
- `station_icao`: `LEMD`
- `market_date`: `2026-08-13`
- `weather_regime`: extreme dry heating / late exact maximum
- `information_trigger`: run-matched early forecast value
- `failure_layer`: portfolio/execution boundary, not bucket selection
- `failure_mode`: correct paper bucket captured, but min-order proof and official closeout pending; adjacent exposures overlap
- `opportunity_status`: captured in experimental paper before move
- `weather_edge`: yes, forward paper
- `timing_edge`: yes
- `execution_edge`: partial
- `evidence_grade`: partial, official pending
- `repair_hypothesis`: frozen early-value cohort plus station-day netting and explicit minimum-order sizing
- `repair_test_status`: `forward_collecting`

## Статус

`partial / correct YES40 captured at34¢ / fresh bid99.2¢ / paper mark +$1.8835 /
official pending / real min-order compliance partial / adjacent exposures must be
netted / no live action`.

## Forward comparison — 14 августа 2026

Следующий Madrid station-day снова дал ранний exact-winner capture, но уже в
чистой Cycle 4 линии `PERSISTENT_VALUE_TOP2`: YES39 был открыт в 10:30:35Z по
VWAP17.142857¢, 5.833 shares при min size5 и GREEN exact LEMD receipt. В отличие
от 13 августа, minimum-order proof полный. TP25/50/90 дали альтернативные
after-cost paper результаты `+$0.30537 / +$0.70451 / +$4.48639`, HOLD mark —
`+$4.78578`; official settlement пока pending.

Это поддерживает широкий Madrid pattern раннего exact capture, но не является
строгим тестом именно `EARLY_FORECAST_VALUE`: 14 августа сработала другая frozen
family. Подробный кейс:
`MADRID_2026-08-14_CYCLE4_39C_CAPTURE_AND_38C_FALSE_LEADER.md`.
