# Москва / UUWW — 2026-08-11, multi-degree receiver YES 26°C

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить YES 26°C дешевле
15¢ после того, как тот же источник и та же станция уже зафиксировали максимум
26°C, но до окончательной переоценки рынка.

**Вердикт: PROVEN для возможности paper-входа.** UUWW уже доказал максимум
26°C; после этого три последовательных пятиминутных снимка дали полный $1 fill
по 9¢, 9¢ и 12¢ с прохождением минимального размера. Polymeteo не открыл
receiver 26°C. Официальный исход пока не наступил, поэтому выигрыш и HOLD PnL
остаются `NO_EVIDENCE`.

Статус: `missed by observer coverage and selection logic / paper-shadow only`.
Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Пользовательский скрин `codex-clipboard-e1a16e64-59ff-429a-8be5-7ec30efa272d.png` | Московский рынок 11 августа позднее показывает 26°C 97.8% | Observed / high; не доказывает fill или settlement |
| Пользовательский скрин `codex-clipboard-88ad5cad-64c0-459f-a1f7-25bc80f90973.png` | 25°C долго торговался около 20–50%, поздно кратко приблизился к 90% и обнулился | Observed / high; точное время курсора неизвестно |
| Server68 `temperature_ladder_books/books_2026-08-11.jsonl` | Same-generation UUWW weather passport и реальные двусторонние книги 26°C | Corroborated / high |
| Server68 `source_aligned_v12_shadow/journal/decisions_2026-08-11.jsonl` | Модель видела положительный 26°C, но single-choice argmax предпочёл дешёвый 27°C | Corroborated / high |
| Server68 jump/lifecycle journals | Для UUWW нет request, observation или action | Corroborated / high |
| Server68 `official_weather_closeouts/latest.json` | Официальный closeout ещё не положен по расписанию | Corroborated / high |

Изображения были сняты около `2026-08-11T13:19:36Z` и `13:20:00Z`
(`16:19` по Москве). Это время скриншота, а не время входа. Часовой пояс
шкалы графика Polymarket неизвестен и не используется для доказательства.

## Временная цепочка

Станция: `UUWW`, `Europe/Moscow` (UTC+3), нативная единица `C`, правило
рынка `nearest_integer`.

Resolution source: `NOAA WRH timeseries Temp / UUWW`. Weather Underground не
является расчётным источником Москвы. NOAA/METAR high-water используется как
оперативное причинное доказательство той же станции, а окончательный paper
close требует финального NOAA/source passport и точного token settlement.

| UTC / Москва | Причинно доступная погода | YES 26°C | Что сделала система |
|---|---|---:|---|
| до 11:08 / 14:08 | Retained максимум 24°C; 25°C не был отдельной сохранённой ступенью | рынок колебался | Покупать 26 только по графику было нельзя |
| 11:08 / 14:08 | NOAA same-station observation перескочил 24→26°C | — | Расчётный источник создал multi-degree jump, но событийный emitter был ошибочно ограничен WU-веткой и не принимал NOAA/UUWW |
| 11:30:58 / 14:30:58 | current=max=26°C, source snapshot 11:27:02Z | bid 18¢ / ask 30¢; $1 даёт 3.33 акции при min 5 | Правильно не открыл $1: минимальный ордер не проходил |
| **11:45:52 / 14:45:52** | max 26°C уже доказан; current позже снизился до 25°C | **bid 8¢ / ask 9¢; $1 = 11.111 акции; min 5** | **Receiver 26°C пропущен** |
| **11:50:57 / 14:50:57** | Тот же доказанный максимум | **bid 8¢ / ask 9¢; ask depth $4,075.67** | Повторно пропущен |
| **11:55:52 / 14:55:52** | Тот же доказанный максимум | **bid 9¢ / ask 12¢; ask depth $1,316.55** | Третье исполнимое окно пропущено |
| 12:00:58 / 15:00:58 | Receiver fact сохраняется | примерно bid 93¢ / ask 94¢ | Основная переоценка уже произошла |
| 13:19 / 16:19 | Официальный день ещё не финализирован | скрин: 26°C 97.8% | UI-цена не считается settlement |

Это не одиночный тонкий принт. Вход был доступен минимум в трёх независимых
поколениях. На первом окне spread 1¢, bid depth $38.94, ask depth $3,124.57;
на втором ask depth $4,075.67. Исполнение $1 не требовало обхода min-order.

## Почему система не взяла правильный градус

### 1. Пробел событийного наблюдателя

`station_max_jump_request` создавался только из WU fast current и только для
станций, присутствующих в `WU_META`. Это неверная архитектурная граница для
Москвы: `UUWW` должна приходить из своего расчётного NOAA/WRH route, а не
добавляться в WU. Стандартный ladder честно сохранил NOAA high-water 24→26 и
стаканы, но jump atomic, forward cohort, transition lifecycle и reprice lab не
получили московское событие вообще.

Это узкая ошибка coverage: данные были в проекте, но не были подключены к
ветке, которая должна реагировать на резкий новый максимум.

### 2. Неверная цель single-choice выбора

V12 shadow в 11:50Z оценивал:

- YES 26°C: probability `0.68761255`, ask 9¢, полный $1 fill,
  expected settlement PnL около `+$6.59`;
- YES 27°C: probability `0.29619798`, ask около 2.1¢ по $1,
  raw expected settlement PnL около `+$12.96`.

Argmax выбрал 27°C, потому что очень дешёвая верхняя корзина математически дала
больший сырой EV. Но 26°C уже был **достигнутым receiver bucket**, а 27°C был
ещё одним недоказанным градусом. Значит tail probability/EV был недостаточно
откалиброван или приоритет состояния `reached` отсутствовал.

Иными словами: фильтры не «зажали» выигрышный вход. Модель видела его, но
архитектура сначала не создала jump-событие, а затем ranking выбрал более
дешёвую лотерею вместо уже достигнутой корзины.

## Альтернативные объяснения

1. **Рынок просто шумел.** Частично возможно, но три повторных двухсторонних
   книги и крупная ask depth противоречат объяснению одним случайным принтом.
2. **25°C был настоящим фаворитом.** Он кратко рос, но source-day maximum уже
   равнялся 26°C. Поэтому после доказанного 26°C YES 25°C не мог быть
   settlement receiver при exact-degree контракте.
3. **Источник или станция не совпадают с рынком.** Не подтверждается: market,
   NOAA/WRH timeseries и retained high-water используют UUWW и дату
   2026-08-11. Отсутствие WU для UUWW нормально — WU здесь не resolution
   source. Ошибка была в том, что jump emitter не принимал NOAA route.
4. **Поздняя UI-цена доказывает выигрыш.** Нет. Официальный settlement pending;
   97.8% — только рыночная оценка.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | yes | NOAA/UUWW same-station retained high-water = 26°C | jump emitter не умел принимать NOAA resolution route |
| Timing edge | yes | факт был сохранён за 15 минут до переоценки | событие не дошло до jump lifecycle |
| Execution edge | yes | 9–12¢, full $1 fill, 8.33–11.11 shares, min 5, repeated depth | single-choice ranking выбрал 27°C |

## Ограниченные контрфакты

При входе $1 по 9¢ fee по действующему 5% контракту составляет около $0.0455.
Если 26°C будет официально рассчитан победителем, выплата 11.111 акций дала бы
примерно `+$10.066` net на такой paper-вход. При $10 и пропорциональном
исполнении это было бы около `+$100.66`, но это **не результат**: официальный
исход пока не доказан, а масштабирование должно отдельно проверять книгу и fee.

Нельзя подменять этот честный HOLD-контрфакт выходом на самом красивом пике.
TP25/TP90/official HOLD нужно сравнить по заранее зафиксированным политикам.

## Связь с прошлыми случаями

Ближайший механизм уже сохранён в
`reports/analysis/operator_lesson_casebook.md`:

- `MOSCOW_UUWW_19C_RECEIVER_BUCKET_LOW_ENTRY_MAY25` — источник уже напечатал
  receiver 19°C, а верхние соседи ещё торговали надежду;
- `MUNICH_EDDM_29C_RECEIVER_30C_UPPER_NO_MAY25` — тот же принцип достигнутой
  корзины против дорогой/дешёвой соседней гипотезы.

С текущей Москвой механизм встречается в `3 matching / 3 comparable reviewed
receiver-lag cases`. Первые два случая слабее по синхронности исполнения;
текущий — первый с тремя точными post-proof поколениями книги. Этого достаточно
для отдельной forward-paper линии, но недостаточно для production promotion.

Learning fingerprint:

- `case_id`: `moscow-2026-08-11-multi-degree-receiver-26c`
- `weather_regime`: multi-degree same-station jump / post-peak receiver
- `information_trigger`: retained high-water 24→26°C
- `failure_layer`: observer coverage + signal ranking
- `failure_mode`: source-specific routing gap (NOAA/UUWW excluded by WU-only emitter); raw-EV upper-tail argmax
- `opportunity_status`: missed by logic
- `weather_edge`: yes
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: proven entry / official outcome pending
- `repair_hypothesis`: source-registry-driven NOAA/UUWW jump receiver cohort with reached-bucket priority
- `repair_test_status`: forward_pending

## Следующий честный тест

Paper/shadow гипотеза `MULTI_SOURCE_MAX_JUMP_RECEIVER_V1`:

1. Эмитить jump request из любого monotonic same-station/date high-water,
   прошедшего identity/date/unit checks, а не только из WU fast.
2. Для скачка `A→B` сохранять receiver `B` и все пересечённые ступени; никогда
   не интерполировать фактически ненаблюдавшийся максимум.
3. После достижения `B` параллельно оценивать receiver `B` и tail `B+1`, но не
   позволять сырому EV дешёвой верхней лотереи скрыть receiver paper-кандидат.
4. Требовать свежую atomic книгу, full fill, min-order, fee, spread и depth.
5. Набрать минимум 20 независимых station-days; сравнить receiver HOLD,
   TP25 и TP90/95, обязательно показать результат без крупнейшей сделки.

Критерий успеха: положительный official receiver PnL после всех затрат и без
крупнейшего случая, ноль identity/date/source нарушений. Критерий отката:
отрицательный результат или любое влияние непроверенного источника.

До этой forward-серии production threshold не ослаблять.

## Статус

`entry opportunity PROVEN / official outcome pending / repair hypothesis forward_pending`.
