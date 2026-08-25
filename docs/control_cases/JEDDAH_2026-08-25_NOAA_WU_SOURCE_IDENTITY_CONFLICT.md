# Джидда / OEJN — 2026-08-25, конфликт NOAA и WU в причинном reached-контуре

## Короткий вывод

Скриншот показывает позднее закрепление `36°C` около `95–100%`, тогда как
оперативный контур Polymeteo успел провести цепочку `33→34→35→36→37°C` и
построить Transition V2 до `YES38`.

Это не доказательство ошибки рынка и не доказательство преимущества модели.
Правила текущего события указывают расчёт по `NOAA / OEJN`, а причинный reached
был взят из `Weather Underground fast current`. В момент WU-события `37°C`
сохранённый NOAA-контекст всё ещё имел high-water `36°C`. Следовательно,
провайдер достигнутого значения не совпадал с провайдером расчёта рынка.

Вердикт по проверяемому утверждению «WU reached 37 был settlement-aligned и мог
причинно разрешать Transition V2 для этого рынка»: **ОПРОВЕРГНУТО**.

Более широкое утверждение «Polymeteo имел раннее исполнимое преимущество по
Джидде»: **НЕ ДОКАЗАНО** до финального NOAA closeout и source-aligned forward
повтора.

## Контракт рынка

- Событие: `Highest temperature in Jeddah on August 25, 2026`.
- Станция по правилам: `King Abdulaziz International Airport / OEJN`.
- Источник расчёта: NOAA WRH timeseries, поле `Temp`.
- Точность: целые градусы Цельсия.
- Финализация: после появления первой точки следующего календарного дня; до
  этого принимаются исправления источника.
- URL: <https://polymarket.com/event/highest-temperature-in-jeddah-on-august-25-2026>

Это отличается от действующего локального паспорта Джидды, который назначил
`Weather Underground daily history / OEJN` официальным источником.

## Что видно на скриншоте

- `36°C` — `95.2%`;
- `37°C` — `4%`;
- `38°C` — `<1%`;
- `30°C or below` — `<1%`;
- перед финальным движением `36/37/38` некоторое время торговались рядом в
  области примерно `35–55%`, после чего `36°C` резко стал доминировать.

Скриншот не показывает точный cursor, bid/ask, глубину, minimum order или
официальный settlement. Поэтому сам график не доказывает исполнимость и не
позволяет привязать вертикальный скачок к конкретному наблюдению.

SHA256 скриншота:
`4652da4fb24ed142f5428636097390822d080e023d3084a65b5a83c311a12b37`.

## Причинная цепочка Polymeteo

Время ниже — UTC; местное время Джидды `UTC+3`.

| WU reached | Exact-next | Causal book | Bid / ask | Нормализованная покупка | FULL / SIMPLIFIED | Основной paper |
|---:|---:|---|---:|---:|---:|---|
| 33 | YES34 | 05:23:36 | — / 0.008 | 109 shares, avg 0.009174, total $1.04954 | 0.998288 / 0.999060 | FILLED |
| 34 | YES35 | 06:17:47 | — / 0.002 | 75.069 shares, avg 0.013321, total $1.04933 | 0.995615 / 0.997229 | OWNER EXISTS |
| 35 | YES36 | 06:37:56 | 0.01 / 0.04 | 25 shares, total $1.048 | 0.993294 / 0.995529 | OWNER EXISTS |
| 36 | YES37 | 06:59:06 | 0.11 / 0.16 | 6.25 shares, total $1.042 | 0.987931 / 0.991346 | OWNER EXISTS |
| 37 | YES38 | 08:20:35 | 0.54 / 0.58 | 5 shares, avg 0.59896, total $3.05485 | 0.942953 / 0.958585 | OWNER EXISTS |

Exact token, generation и book hash были сохранены для всех пяти карточек.
Основной paper-владелец остался в `YES34`: `109` shares, total cost
`$1.04954`, статус `PAPER_FILLED`. Realized TP, свежий open mark и официальный
settlement отсутствуют; их нельзя смешивать или додумывать.

## Конфликт в момент WU reached 37

- WU observation: `37°C` в `08:17:02Z` (`11:17:02` local).
- Atomic request: `08:20:21Z`.
- Exact causal book YES38: `08:20:35Z`.
- Observation → book: около `213.5 s`, то есть меньше пяти минут.
- NOAA aviation context в том же atomic bundle:
  - current `35°C` на наблюдении `07:00Z`;
  - retained station-day high-water `36°C`;
  - high-water first seen системой `08:14:27Z`.
- WU intraday row около `08:13:47Z` также ещё показывал максимум `36°C`.

Тем не менее поле
`causal_reached_source_identity_required` было `false`, а причина —
`legacy_station_location_identity`. Поэтому WU `37°C` стало reached floor и
обнулило вероятности всех корзин `≤36`, хотя settlement-aligned NOAA ещё не
подтверждал 37.

## Почему это произошло в коде

`work/capture_wu_fast_current.py` требует exact observation identity только
если для станции заранее задан `settlement_expected_observation_id` или
`causal_reached_block_reason`. Для legacy location identity проверка становится
`NOT_REQUIRED`, и `station_max_jump_request()` пропускает событие.

`core/weather_market_source_contract.py` затем считает любой доступный WU fast
для совпадающих station/date признаком WU-рынка и назначает роли WU, не сверяя
их с event-specific правилами Polymarket. Поэтому локальный station code `OEJN`
совпал, но identity провайдера `NOAA` против `WU` потерялась.

## Producer reconciliation

Проверены четыре релевантных текущих контура Transition V2:

1. Canary observer создал пять карточек.
2. Main paper bridge открыл только `YES34`, остальные отклонил из-за владельца
   station-day.
3. `OWNER_BLOCKED_SHADOW` не создал строку: все события были до его forward
   boundary `2026-08-25T10:25:00Z`.
4. `OPERATIONAL_EDGE_SHADOW` не создал пару: события были до его boundary
   `2026-08-25T14:00:00Z`.

Это локальное покрытие активных контуров для данного события, а не доказанный
полный инвентарь всех исторических стратегий.

## Что было захвачено и что упущено

Захвачено:

- быстрые температурные ступени;
- atomic bundles;
- exact-token causal books;
- FULL/SIMPLIFIED оценки;
- minimum size, tick size и нормализованная стоимость;
- основной paper receipt.

Упущено:

- event-specific settlement provider до разрешения reached;
- fail-closed блокировка `NOAA != WU`;
- settlement-aligned NOAA reached 37 (его наличие пока не доказано);
- официальный D+1 closeout.

## Решение по ремонту

Нужен узкий ремонт source authority, а не формул, порогов или owner:

1. В event contract хранить provider + station + variable + unit + date.
2. Разрешать causal reached только при exact provider identity с контрактом.
3. Для NOAA-рынка оставлять WU fast наблюдательным контекстом, но запрещать ему
   поднимать reached floor, менять probability surface и создавать paper-entry.
4. При несовпадении ставить `SOURCE_IDENTITY_CONFLICT` без fallback.
5. После новой activation boundary подтвердить два независимых station-day.

Старые карточки и позицию не переписывать. Джидду 25 августа использовать как
диагностический отрицательный случай, а не как forward-доказательство ремонта.

## Что ещё нужно для закрытия

- финальный NOAA `Temp` за OEJN 25 августа после точки следующего дня;
- официальный settlement Polymarket;
- exact final WU row только для измерения расхождения источников;
- два новых forward-case после отдельной source-authority boundary;
- негативный regression test: WU observation не может авторизовать reached в
  NOAA-settled market даже при совпадающем ICAO.
