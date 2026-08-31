# Веллингтон / NZWN — 2026-08-14, поздний перенос 14°C → 13°C

Paper/shadow forensics only. Этот разбор не разрешает live-сделки и не меняет
production-логику, пороги риска, ордера или уведомления.

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить YES 13°C до поздней
переоценки примерно к 100% и тем самым поймать показанное движение.

**Вердикт: UNPROVEN.** Скриншоты и расчётный источник подтверждают направление:
рынок поздно перенёс почти всю вероятность с 14°C на 13°C, а Weather Underground
сейчас показывает максимум 13.0°C. Но в локальном архиве нет ни сохранённого
решения Polymeteo по NZWN за 14 августа, ни исторического стакана 13/14°C, ни
receipt-timed снимка источника до движения. Поэтому реальная возможность входа,
fill и PnL не доказаны.

Классификация возможности: `indeterminate; visible move, system capture and
execution unproven`. Официальный расчёт рынка на момент разбора ещё не завершён:
Polymarket показывает `umaResolutionStatus=proposed`, `active=true`,
`closed=false`.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин события, SHA256 `4c39f487...98d0d`, mtime `2026-08-14T12:17:12Z` | 13°C отображается 100%; на графике виден переход примерно из низких однозначных значений к 100% | Observed / high для UI; не доказывает fill или официальный исход |
| Скрин 14°C, SHA256 `5583c56b...175`, mtime `2026-08-14T12:17:31Z` | 14°C отображается 0%, `under review`; до обвала торговался главным образом около 40–70% | Observed / high для UI; шкала времени и стакан отсутствуют |
| Gamma event `836970`, проверен `2026-08-14T12:20Z` | Правила, NZWN, whole-degree Celsius, WU Daily Observations; 13°C proposed 99.95%, 14°C proposed 0.05% | Corroborated / high для текущего состояния, не исторический book |
| WU-web historical endpoint, NZWN, local date `2026-08-14`, проверен в ходе разбора | 48 наблюдений, максимум 13.0°C, bucket 13°C, status OK | Corroborated / high для текущего расчётного источника |
| Поиск `NZWN` + `2026-08-14` в `data/`, `outputs/`, `reports/`, `docs/` | Локального observer/decision/book журнала этого события нет | Corroborated absence in current archive; не доказывает отсутствие внешней торговли |

Правила требуют максимум именно из таблицы `Daily Observations`, а не из
summary `Day High & Low`. Рынок не должен рассчитываться до первой точки
следующей локальной даты; последующие исправления после этой точки не учитываются.

## Разделённые часы

- Capture UTC: `2026-08-14T12:17:12Z` и `2026-08-14T12:17:31Z`.
- Время артефактов в интерфейсе пользователя: `15:17:12` и `15:17:31` EEST.
- Станция: `Pacific/Auckland`; при capture это примерно `2026-08-15 00:17` NZST.
- Шкала графика Polymarket: `unknown`; подписи `12:00` без cursor timestamp не
  переводятся ни в UTC, ни во время станции.

## Что можно восстановить

| Этап | Доступное тогда | Рынок | Решение Polymeteo |
|---|---|---|---|
| Ранний/средний участок | Погода и receipt-time не сохранены | 14°C примерно 40–60%; 13°C примерно 25–35% по визуальной оценке | неизвестно |
| Перед финальным переносом | Точный источник и время первого 13°C доказательства отсутствуют | 14°C кратко около 65–70%; 13°C около низких однозначных значений | неизвестно |
| Поздний перенос | Причина и точное время неизвестны | 13°C ступенчато растёт к 100%; 14°C падает через ~20% к 0% | исторического book/fill нет |
| Capture после местной полуночи | WU-web history сейчас: max13.0°C / 48 observations; first next-date point предположительно уже возможен, но его timestamp не сохранён | 13°C 99.95–100%; 14°C 0–0.05%; status proposed/under review | новая ставка уже не является исследуемым ранним входом |

Цифры раннего графика являются приблизительным чтением изображения, не
котировками исполнения.

## Альтернативные объяснения позднего движения

1. **Новый receipt/correction расчётного WU-источника около смены локальной
   даты.** Самое сильное объяснение: правила специально ждут первую точку
   следующего дня, capture сделан около 00:17 NZST, а текущий Daily Observations
   даёт 13°C. Точный receipt timestamp не сохранён, поэтому уверенность medium.
2. **Участники раньше увидели, что дневной максимум останется 13°C.** Совместимо
   с финальным переносом 14→13, но погода и стакан до движения отсутствуют.
3. **Расхождение Daily Observations и Day High & Low либо поздняя правка WU.**
   Правила явно выделяют этот риск; снимков обоих представлений до/после нет.
4. **Тонкий print или особенность UI-графика.** Не исключено для отдельных
   скачков. Общий event volume около `$65.9k` ослабляет, но не устраняет это
   объяснение: time-specific depth неизвестна.

## Три преимущества

| Edge | Статус | Что известно | Чего не хватает |
|---|---|---|---|
| Weather edge | **unknown** | текущий WU Daily Observations подтверждает 13°C | причинный прогноз/наблюдение до repricing |
| Timing edge | **unknown** | рынок сделал крупный поздний перенос | receiver timestamp, alert и decision journal |
| Execution edge | **unknown** | текущие API-цены и min order 5 известны | исторический bid/ask/depth/fee и симуляция fill в дешёвом окне |

Outcome quality: **source-confirmed, market proposed, not formally settled**.
Decision quality: **not auditable** — решения или позиции по этому событию в
архиве не найдены.

## Сравнение с накопленной базой

- `wellington-2026-07-25` — прямой station/contract аналог, но тоже screenshot-
  only: 12°C около 91%, outcome и execution не доказаны. Это показывает, что
  прежняя Wellington-выборка ещё не стала эксплуатационным доказательством.
- `singapore-2026-08-12-reached-32c-source-conflict-and-33c-whipsaw` — соседние
  buckets действительно многократно менялись местами, но там были сохранены
  книги, source conflict и paper fills. Wellington такой доказательной базы не
  имеет.
- `buenos-aires-2026-08-12-market-lead-12c-adverse-no12` — рынок опередил
  retained source перед поздним exact-bucket переходом. Это правдоподобный, но
  не доказанный механизм для NZWN.
- `busan-2026-08-11-price-only-dislocation-31c` — крупное дешёвое окно оказалось
  исполнимым и было упущено из-за отсутствия price-trigger. Его нельзя переносить
  на Wellington без исторического book.

Recurrence count: `3 matching late adjacent-bucket transfer cases / unknown
denominator in the full production stream` — Singapore 2026-08-12,
Buenos Aires 2026-08-12 и Wellington 2026-08-14. Это не частота стратегии и не
win rate.

## Проверка прежнего исправления

Предыдущие кейсы требовали event-driven source receipt, price-only recheck и
раздельное хранение source/market timestamps. Для Wellington тест
**AMBIGUOUS/NOT TESTABLE**: текущий локальный архив вообще не содержит NZWN
observer/decision/book записей за дату. Это не доказанный отказ логики; это
непокрытый контур наблюдения или неполный архив.

Сохраняемый safeguard: не считать 100% на графике или `proposed` официальным
settlement и не объявлять упущенную прибыль без причинной цены исполнения.

## Learning fingerprint

- `case_id`: `wellington-2026-08-14-late-13c-14c-proposed-flip`
- `station_icao`: `NZWN`
- `market_date`: `2026-08-14`
- `weather_regime`: `marine/cloud-limited inferred; low confidence`
- `information_trigger`: `unknown late source receipt or market discovery near local date rollover`
- `failure_layer`: `observer/data coverage`
- `failure_mode`: `no causal NZWN source, decision or historical book retained for a large adjacent-bucket transfer`
- `opportunity_status`: `indeterminate; visible move, capture unproven`
- `weather_edge`: `unknown`
- `timing_edge`: `unknown`
- `execution_edge`: `unknown`
- `evidence_grade`: `source-confirmed / market proposed / execution unproven`
- `repair_hypothesis`: `receipt-timed NZWN settlement-source plus paired 13/14 CLOB capture around next-date publication`
- `repair_test_status`: `forward_paper_required`

## Следующий честный тест

На следующих пяти независимых NZWN station-days, только paper/shadow:

1. Сохранять WU `Daily Observations` max, число точек, publication/receipt time
   каждые 1–2 минуты от двух часов до местной полуночи до первой точки нового дня.
2. В тот же atomic snapshot сохранять bid/ask/depth/fee/min-size всех central и
   adjacent buckets, особенно текущего max и max+1.
3. При изменении source max, числе наблюдений или расхождении summary/history
   выполнять recheck не позже пяти минут; только после него строить paper fill.
4. Метрики: source-change→recheck latency, доля снимков с полным book,
   `$1/$5/$10` executable VWAP, official outcome, after-cost HOLD и TP25/50/90.
5. Успех: не менее 95% atomic coverage и recheck ≤5 минут без ставок по одному
   UI-графику. Stop/rollback: guard разрешает entry при source conflict либо
   suppresses новый доказанный градус после fresh receipt.

До этой проверки production thresholds не менять.
