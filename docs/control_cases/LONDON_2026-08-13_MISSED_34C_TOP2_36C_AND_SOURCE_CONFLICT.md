# Лондон / EGLC — 2026-08-13, пропущенная 34°C, ставка на 36°C и конфликт источников

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо взял `YES 34°C` до позднего
движения рынка к 99%.

**Вердикт: CONTRADICTED.** Позиции `YES34` в лабораторном state нет. Система
открыла ранний `YES33` и утром 13 августа `YES36`. Последний действительно
имел краткое прибыльное окно, но затем почти обнулился. Скрин показывает
`34°C 99.4%`, однако это пока не официальный settlement.

Отдельный контрфактический тезис — что `YES34` можно было купить в сохранённом
стакане — **PROVEN только для paper/execution**: было семь `$1` snapshots,
которые проходили minimum size 5, с лучшим средним ask 17–20¢. Но в эти окна
settlement-authorized максимум ещё не достиг 34°C. Поэтому строгий new-money
вход не доказан; пропуск относится к forecast-value ranking, а не к ошибочному
отключению settlement-защиты.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-ff06a4d8-b909-4a0e-9158-4678a79d20d2.png`, SHA256 `4c3b3f2b…` | UI показывает 34°C 99.4%; 35/36 ниже1%; ранее 35/36 долго лидировали | Observed / high для UI, не fill и не official result |
| Метаданные PNG | Снимок создан `2026-08-13T16:56:20Z` (`17:56 Europe/London`) | Observed / high |
| server68 `temperature_ladder_books/books_2026-08-13.jsonl` | 205 сохранённых YES34 books; семь `$1` fills прошли min5 | Corroborated / high |
| server68 `weather_reprice_strategy_lab_v1` state/evaluation archive | Actual entries: YES33 и YES36; exact34 отсутствует; P34/P35/P36 и выбор PERSISTENT_VALUE_TOP2 сохранены | Corroborated / high |
| server68 source-authority audit | Поздний authorized max34 против operational max35; source conflict; new positive entry blocked | Corroborated / high |
| server68 official closeout | `station_day_registered_closeout_not_due` | Corroborated / high |

Ось графика Polymarket не имеет видимого timezone и cursor-times. Поэтому
визуальные уровни графика не используются как доказательство книги или PnL.

## Контракт и временная шкала

- Город / станция: London / `EGLC`.
- Часовой пояс: `Europe/London` (UTC+1).
- Нативная единица: Celsius.
- Корзины: exact degree, `nearest_integer`.
- Settlement source: Weather Underground intraday/history, точная станция
  `EGLC:9:GB`.

| UTC / London | Что было известно | Книга / действие | Вывод |
|---|---|---|---|
| 12 Aug 06:05 / 07:05 | EARLY_RUN_MATCHED | Actual `YES33`, avg ask3¢, total `$1.0485` | Ставка ниже будущей 34; последний proven mark около `−$0.676` |
| 13 Aug 06:20 / 07:20 | forecast mean34.953; P34=20.67%, P35=29.81%, P36=24.43%; running max21 | YES34 ask27¢; `$1` only3.70 shares < min5 | 34 видна, но по `$1` не проходит minimum order |
| 06:35 / 07:35 | authorized/operational max21; receipt stale for new money | YES34 bid16¢, ask18¢, `$1` VWAP18.1923¢, 5.497 shares | Первый executable forecast-value window; reached/settlement edge отсутствует |
| 07:10 / 08:10 | `HEATING_LIMITED`, same probability surface | Actual `YES36`, avg ask18¢, 5.556 shares, fee4.1¢, total `$1.041` | Top-2/value selector предпочёл +2°C корзину, а не34 |
| 07:25 / 08:25 | Market repriced 36 | First profitable exit available | Timing edge по36 был реальным, но кратким |
| 09:25–09:30 / 10:25–10:30 | operational max27, intraday authorized evidence24 and not fresh | YES34 `$1` avg20/19¢, exactly5/5.263 shares | Ещё два executable forecast windows; strict authority всё ещё отсутствует |
| 10:45–11:00 / 11:45–12:00 | operational max31→32, intraday max30 | YES34 `$1` avg18/17/20/18¢, 5–5.882 shares | Самое дешёвое min-size окно; 34 ещё не reached |
| 12:30 / 13:30 | operational max34, intraday proof31 | YES34 ask37¢, only2.70 shares | Fast source уже видит34, но settlement proof отстаёт и `$1` не проходит min5 |
| 14:30 / 15:30 | operational max35, intraday authorized max34 | YES34 ask51¢, only1.96 shares | Правильная settlement корзина известна, но strict guard видит conflict35/34 |
| 15:25 / 16:25 | receipt PROVEN max34, operational35 | YES34 bid94¢/ask97¢, только1.03 shares | Уже поздно и ниже minimum order |
| 16:50 / 17:50 | Last proven YES36 bid около0.2¢ | Full-equivalent mark `−$1.035` | Верхняя ставка почти полностью проиграна |
| 16:56 / 17:56 | Скрин | 34°C 99.4%, 35/36 ниже1% | Displayed winner системой не взят; official pending |

## Исполнимость YES34

Из 205 сохранённых books только семь `$1` snapshots удовлетворяли
`shares >= order_min_size=5`:

- `06:35Z`: VWAP18.1923¢, 5.497 shares;
- `09:25Z`: 20¢, 5 shares;
- `09:30Z`: 19¢, 5.263 shares;
- `10:45Z`: 18¢, 5.556 shares;
- `10:50Z`: 17¢, 5.882 shares;
- `10:55Z`: 20¢, 5 shares;
- `11:00Z`: 18¢, 5.556 shares.

Если использовать `06:35Z` entry и поздний сохранённый bid98¢, бумажный
контрфактический PnL после 5% taker fees был бы около `+$4.34` на `$1` stake.
Это **не фактическая позиция** и не официальный PnL. После 11:00Z цена могла
оставаться визуально привлекательной, но `$1` уже обычно не удовлетворял
minimum order; график сам по себе этого не показывает.

## Почему система выбрала не тот градус

На frozen surface, использованной утром:

- `P34 = 20.67%`;
- `P35 = 29.81%`;
- `P36 = 24.43%`.

34°C была третьей по модельной вероятности. Линия
`PERSISTENT_VALUE_TOP2` увидела 36°C по 18¢ против 24.43% и выбрала её как
более сильный value candidate. При этом 34°C по18.192¢ против20.67% тоже
имела небольшой forecast edge, но не попала в top-2/ranking. Это не слепота
источника и не отсутствие стакана: ошибка находится в выборе и netting
взаимоисключающих корзин.

## Погода, источник и причинность

- Рано утром IFS/AIFS/Herbie действительно поддерживали область34–36°C;
  выбор36 не был абсурдным hindsight-входом.
- До 11:00Z settlement high-water был только21–30°C. Поэтому покупка34 могла
  быть только forecast-value paper hypothesis, не reached-bucket trade.
- Позже settlement-station intraday зафиксировал max34, тогда как fast
  operational source поднялся до35. Source-authority audit выставил `BROKEN`,
  `new_positive_paper_entry_allowed=false` и
  `operational_only_source_controls_probability_surface`.
- Эта поздняя блокировка правильная: operational35 не имеет права подменять
  settlement-authorized34. Ослаблять её ради красивого графика нельзя.

## Три преимущества

| Преимущество | Статус | Объяснение |
|---|---|---|
| Weather edge | **PARTIAL** | Forecast уже давал P34=20.67%, но точный reached/settlement proof пришёл позже |
| Timing edge | **PROVEN counterfactual for34; transient actual for36** | Для34 существовали семь min-size окон; по36 был краткий прибыльный exit |
| Execution edge | **PROVEN for saved books** | Bid/ask, `$1` VWAP, depth, min-size и fees восстановлены; реального ордера не было |

## Сравнение с контролями

Ближайшие механизмы:

1. [`HELSINKI_2026-08-13_MISSED_19C_UPPER_SURFACE_AND_TRANSIENT_18C_TP.md`](HELSINKI_2026-08-13_MISSED_19C_UPPER_SURFACE_AND_TRANSIENT_18C_TP.md): exact19 пропущен, 20/21/22 получили upper exposure, а проигравшая18 дала transient TP.
2. [`WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md`](WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md): max26 виден, surface держит массу на29/30, receiver26 не создаётся.
3. [`LONDON_2026-08-03_WU_29C_VS_FALSE_31C_MAX.md`](LONDON_2026-08-03_WU_29C_VS_FALSE_31C_MAX.md): тот же EGLC, но прежний дефект был подменой WU29 ложным running max31.

Текущий случай отличается от 3 августа: exact source identity теперь сохранена,
а поздний conflict34/35 блокируется fail-closed. Значит source-authority repair
сработал. Незакрытый повтор — ranking верхних корзин и отсутствие единого
station-day portfolio. В узкой когорте Helsinki13/Wuhan13/London13 displayed
или reached central bucket не был фактически куплен в `3/3`; это механизм для
forward shadow, но ещё не доказательство прибыли.

## Альтернативные объяснения

1. **«36 была просто плохой случайностью».** Частично: на входе она имела
   положительный model edge и краткий прибыльный exit. Но выбор36 при наличии
   executable34 повторяет upper displacement в других городах.
2. **«Надо было купить34 сразу».** Только как paper forecast-value. Exact
   settlement-reached thesis тогда не существовал.
3. **«Market graph доказывает лёгкие деньги».** Нет: большинство поздних
   `$1` fills не проходили min5; official settlement ещё не получен.
4. **«Нужно убрать source-conflict guard».** Нет: он предотвратил использование
   operational35 как settlement truth и является правильной защитой.

## Чему учим проект

Не менять основную формулу по этому скрину. Добавить frozen forward-paper
контроль `CENTRAL_BUCKET_VALUE_RECEIVER_V1` рядом с уже существующим reached
receiver:

1. На каждом forecast-value trigger оценивать central/top-1/top-2 корзины как
   один взаимоисключающий station-day portfolio.
2. Не отбрасывать central bucket только потому, что она третья по surface,
   если её after-cost edge положителен и min-size исполнение доказано.
3. Ограничивать суммарный stake на station-day; YES33/34/35/36 не считать
   независимыми идеями.
4. При reached/settlement GREEN отдавать приоритет authorized bucket; при
   operational/settlement conflict запрещать новые деньги, но сохранять
   counterfactual books.
5. Сравнивать TP25/50/90/HOLD только по official closeouts, отдельно показывая
   результат без крупнейшего winner.

## Что остаётся неизвестным

- официальный winner и официальный settlement PnL;
- точные cursor-times UI-графика;
- существовала ли вне сохранённых snapshots лимитная очередь34, которая была
  бы фактически заполнена;
- повторится ли central-third receiver edge на независимой forward-когорте.

## Learning fingerprint

- `case_id`: `london-2026-08-13-missed-34c-top2-36c-source-conflict`
- `failure_layer`: probability ranking and station-day portfolio coherence
- `failure_mode`: executable central34 omitted while upper36 selected
- `weather_regime`: extreme heat / forecast34–36 / late source divergence
- `information_trigger`: positive central forecast edge before settlement print
- `opportunity_status`: paper forecast opportunity missed; strict correctly filtered
- `evidence_grade`: partial, official pending
- `repair_hypothesis`: `CENTRAL_BUCKET_VALUE_RECEIVER_AND_STATION_DAY_NETTING_V1`
- `repair_test_status`: `forward_only_pending`

## Статус

`partial / exact34 not captured / seven executable counterfactual windows /
actual36 transient TP then loss / late source conflict correctly blocked /
official closeout pending / forward-only repair proposed`.
