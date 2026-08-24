# Веллингтон / NZWN — 2026-08-21, быстрый источник не удержал 15°C

Paper/shadow forensics only. Кейс не разрешает live-сделки, не меняет формулу,
выбор корзины, размер, owner, риск, ордера или Telegram.

## Что проверяем

**Утверждение:** после ремонта наблюдения Polymeteo увидел 15°C на NZWN раньше
рынка и мог причинно и исполнимо купить YES15 до переоценки.

**Вердикт: CONTRADICTED.** Станция и дата совпадают, стаканы сохранены, но
оперативный weather.com/WU current endpoint в критический период удерживал
`local_day_max_native=14.0`. Строгая почасовая история позже показала 15°C в
`13:30 NZST` (`01:30Z`), впервые получена коллектором в `02:15:07Z`. Рынок YES15
уже перешёл с `37/38¢` в `01:25:59Z` к `94/95¢` в `01:30:47Z`. Следовательно,
сигнал 15°C не дал системе опережения рынка.

## Простое значение

- Погодный глаз не смотрел на другую станцию: и оперативный, и расчётный путь —
  `NZWN:9:NZ`.
- Проблема во времени и представлении данных: current endpoint не сохранил
  короткий пик 15°C в своём дневном максимуме, а history endpoint опубликовал его
  после рыночного скачка.
- Купить YES15 около 38¢ было технически возможно до скачка, но тогда это была
  бы прогнозная ставка, а не сделка по уже подтверждённому 15°C.
- Фактическая экспериментальная paper-позиция была YES13 по 38¢, открыта
  `2026-08-20T12:29:07Z`; она не была заменена на 14/15. Это open paper state,
  не realized TP и не official PnL.

## Хронология

| Время UTC / NZST | Погода | Исполнимый рынок | Вывод |
|---|---|---|---|
| `00:15Z` / `12:15` | current 13°C, retained max 14°C | YES14 ask 83¢; YES15 ещё не подтверждён погодой | 14°C уже достигнут, но дорог и меньше 5 shares на $1 |
| `01:25:59Z` / `13:25:59` | оперативный max всё ещё 14°C | YES15 bid/ask `37/38¢`, $1 = 2.63 shares; для min5 нужен адаптивный бюджет около $1.90 плюс издержки | исполнимое прогнозное окно, не reached15-сигнал |
| `01:30Z` / `13:30` | строгая история позднее записала наблюдение 15°C | — | физический пик произошёл |
| `01:30:47Z` / `13:30:47` | строгой квитанции у системы ещё нет | YES15 уже `94/95¢` | рынок переоценился практически одновременно с наблюдением |
| `01:40:53Z` / `13:40:53` | current endpoint показывает current14/max14 | YES15 уже около вершины | быстрый источник короткий 15°C не удержал |
| `02:15:07Z` / `14:15:07` | history впервые доставляет 15°C; running high-water 15 | YES15 около 99¢ | подтверждение пришло примерно на 44 минуты позже рынка |

## Что доказано

- **PROVEN:** station identity NZWN, local date, 15°C observation at 01:30Z,
  collector first-seen at 02:15:07Z, same-day books, YES15 37/38¢ at 01:25:59Z
  and 94/95¢ at 01:30:47Z, experimental YES13 position.
- **PARTIAL:** 15°C является наиболее вероятным итогом и отображается 100% на
  скриншоте, но официальный D+1 closeout ещё не опубликован.
- **NO_EVIDENCE:** исполнимый TP по реально открытой YES15 позиции — такой позиции
  не было; официальная прибыль/убыток по дню отсутствует.
- **CONTRADICTED:** утверждение, что после ремонта оперативный источник дал
  reached15 раньше рыночной переоценки.

## Проверка предыдущего ремонта

Ремонт сохранения источника и стаканов **SUPPORTED**: теперь причинная картина
восстанавливается без догадок. Торговое обещание «оперативный reached раньше
рынка» для этого дня **CONTRADICTED**. Edge Receipt не блокировал сделку, но
канонического сигнала по NZWN|2026-08-21 в журнале нет; сохранился только контроль
следующего дня. Это отдельный пробел доставки решения, а не причина ослаблять
погодные или ценовые проверки.

## Следующий безопасный тест

1. Добавить read-only сверку `current day max` против свежего high-water
   METAR/history для той же NZWN/date и писать видимый `SOURCE_MAX_DIVERGENCE`.
2. При расхождении сохранять парные книги max/max+1 и latency, но не создавать
   вход и не менять selector.
3. Проверить следующие 5 независимых NZWN-дней: сколько коротких history-пиков
   пропускает current endpoint и появляется ли хотя бы 5 минут опережения рынка.
4. Отдельно проверить доставку каждого естественного NZWN-кандидата в Edge
   Receipt с конечным статусом; receipt остаётся fail-open.
5. После официального closeout дополнить official result отдельно от open mark и
   realized paper TP.

## Learning fingerprint

- `case_id`: `wellington-2026-08-21-fast-source-missed-15c-market-coupled-reprice`
- `station_icao`: `NZWN`
- `failure_layer`: `source timing / proposal observability`
- `failure_mode`: `operational current max stayed14 while strict history later exposed a short15 peak; no canonical receipt for the station-day`
- `weather_edge`: `not proven before market`
- `timing_edge`: `negative; strict receipt lagged first market reprice by about44 minutes`
- `execution_edge`: `YES15 executable before reprice, but only as unconfirmed forecast and below5 shares at $1`
- `repair_hypothesis`: `read-only same-station max divergence diagnostic plus mandatory candidate receipt status`
- `repair_test_status`: `forward_shadow_required`

Скриншоты: SHA256 `477440b7...645d` и `389af46e...67b0`.
