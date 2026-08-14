# Манила / RPLL — 2026-08-13, reached 28°C не имели отдельной receiver-линии

## Что проверяем

**Утверждение:** после фактического достижения RPLL 28°C проекту не хватало
отдельной prospective paper/shadow-линии, которая всегда сравнивает уже
достигнутую settlement-authorized корзину с `next-degree` и upper tail, не
подменяя receiver корзиной с большей внутренней вероятностью.

**Вердикт: PROVEN для physical/execution window и PARTIAL для раннего strict
entry.** Ladder сохранил post-hit стаканы YES28 по 5.3–7¢ с полностью исполнимым
`$1` и размером выше exchange minimum 5. Победившая корзина не была открыта ни
одной лабораторной линией; вместо неё лаборатория держала 29/30/32°C. Однако
сохранённый lifecycle receipt по 6¢ был создан **до достижения 28°C** как
`JUMP_PLUS_1_YES` при trigger max27. Его отказ по `COOLING_STARTED` был правильным
для next-degree и не доказывает ошибку heating-фильтра. Кроме того, имеющийся
source-authority `GREEN` receipt является поздним latest-срезом; exact-generation
GREEN в раннем дешёвом окне пока не доказан.

Официальный исход Polymarket ещё не финализирован. Скрин и поздний bid доказывают
рыночное движение и исполнимый mark, но не официальный settlement PnL. Live,
orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-40b1d22f-4d40-4efe-80e5-8933cf24f7f2.png`, SHA256 `5a21ccab…` | UI около 08:59Z показывает 28°C 97.4%, 29°C 3%, 30/31 ниже 1% | Observed / high для UI, не fill и не settlement |
| Server68 `temperature_ladder_books/books_2026-08-13.jsonl` | RPLL books, same-generation weather facts, `$1` VWAP, depth и min size | Corroborated / high |
| `weather_source_authority_audit_v1/latest.json` | поздний exact station/date, authorized max28, blockers отсутствуют; не доказывает ранний receipt | Corroborated / medium |
| `station_jump_transition_lifecycle_v1/state.json` | pre-hit YES28 по 6¢ как `JUMP_PLUS_1_YES` был корректно отклонён при cooling | Corroborated / high |
| `weather_reprice_strategy_lab_v1/state.json` | Лаборатория открыла 29/30/32°C, но не 28°C | Corroborated / high |
| `weather_architecture_repair_shadow_v1/latest.json` | Поздний receiver28 появился только при ask99¢ и уже не имел after-cost edge | Corroborated / high |

Файловое время скрина: `2026-08-13T08:59:51Z`, то есть 16:59:51 в
`Asia/Manila`. Часовой пояс оси графика и точные cursor-times неизвестны.

## Причинная временная линия

Контракт: `RPLL`, `Asia/Manila`, Celsius, `nearest_integer`, exact token YES28.

| UTC / Manila | Погода и доступное состояние | Стакан YES28 | Вывод |
|---|---|---:|---|
| 00:00:51 / 08:00 | current/max27, `morning_build` | bid7¢ / ask10.4¢; `$1` avg10.4¢, 9.62 shares | Pre-hit opportunity существовал, но overshoot ещё реален |
| 01:25:37 / 09:25 | aviation same-station high-water впервые достиг28 | bid2.3¢ / ask7¢; `$1` avg7¢, 14.29 shares | Первый доказанный post-hit receiver window |
| 01:50–02:00 / 09:50–10:00 | max28 удерживается | ask6¢; `$1`=16.52–16.67 shares | Lifecycle фактически оценил receiver около этой цены |
| 01:55:39 / 09:55 | max28; exact basket уже физически достигнут | bid2.2¢ / ask5.3¢; `$1` avg5.371094¢, 18.62 shares | Лучшее доказанное post-hit исполнение |
| lifecycle evaluation, до high28 | trigger max27, `EXPECTED_PEAK_WINDOW`, `COOLING_STARTED` | next-degree YES28 avg6¢, bid5.9¢ | Корректный отказ: для ещё не достигнутого `+1` heating не доказан |
| 03:15 / 11:15 | current26, max28 удерживается | цена уже выше раннего окна | Cooling усиливает receiver thesis |
| 03:55–04:00 / 11:55–12:00 | рынок начинает устойчивую переоценку | bid/ask52.9/54¢, затем61.1/64¢ | Дешёвое окно закрыто |
| 06:25:40 / 14:25 | лаборатория всё ещё смотрит выше | YES30 avg6.153846¢, model P30=43.18% | Неверная upper-basket entry; поздний mark около −$1.031 |
| 08:55:41 / 16:55 | UI почти определился | bid94.7¢ / ask98.2¢, top bid size17.32 | Ранние 16.67 shares можно было закрыть целиком |
| 08:59 / 16:59 | screenshot | 28°C 97.4% | Наблюдаемый, но не официальный итог |

Если считать только доказанный `$1` вход по 6¢ и сохранённый executable bid
94.7¢ около времени скрина, контрфактический mark после 5% entry/exit fees равен
примерно `+$14.69`. Это не реализованный и не официальный PnL.

## Что сделала система

- Точная станция и physical high28 доказаны ladder/aviation receipt; поздний
  authority receipt дал max28 без blockers, но ранняя strict-authority смежность
  остаётся недоказанной.
- Стакан работал: `$1` fully filled и minimum order проходил.
- Event/lifecycle path работал правильно для pre-hit `+1`; его heating gate
  сохраняем.
- Архитектурный пробел находится в другом месте: reached receiver не имел
  отдельной frozen линии, а `CENTRAL_RECEIVER` до terminal-фазы мог выбирать
  максимум по probability между current и next, смешивая две разные роли.
- Поздний architecture-repair observer правильно назвал 28°C
  `CENTRAL_RECEIVER`, но сделал это уже при ask99¢, когда edge исчез.
- Основная reprice-лаборатория выбрала 29/30/32°C. Для 30°C 14:25 local она
  использовала P30=43.18% и среднюю цену 6.15¢; поздний proven bid1‰ дал mark
  около `−$1.031` на один уникальный `$1` entry. Множество TP/HOLD строк —
  policy mirrors одного exposure, а не независимые сделки.

## Почему график сам по себе был недостаточен

График позволяет увидеть победителя задним числом, но не доказывает ранний ask,
глубину, minimum size, источник или время достижения температуры. Здесь вывод
стал PROVEN только после соединения скрина с RPLL high-water, authority receipt,
ladder books и сохранённым lifecycle rejection.

## Сравнение с предыдущими кейсами

- **Ухань 13 августа:** достигнутые 26°C тоже были дешёвыми, но settlement
  authority отсутствовал; strict filter был оправдан, paper receiver пропущен.
- **Москва 11 августа:** reached26 был виден, но выбор сместился в hotter basket.
- **Шанхай 12 августа:** положительный контроль — reached27 был куплен рано и
  переоценён рынком.
- **Стамбул 11 августа:** отрицательный контроль — подтверждение пришло только
  при слишком дорогой/невалидной для `$1` цене.

Манила сильнее Ухани по physical/execution evidence, но слабее первоначальной
формулировки по information-time authority: ранний exact-generation GREEN
receipt не сохранён. Поэтому нельзя ослаблять strict authority gate; допустим
только новый prospective receiver observer.

## Чему учим проект

Не ослаблять все фильтры. Разделить две взаимоисключающие гипотезы:

1. `REACHED_BUCKET_RECEIVER`: authorized same-station max уже находится в
   корзине; heating confirmation не требуется, а overshoot учитывается как риск.
2. `NEXT_DEGREE_OVERSHOOT`: требует причинного подтверждения продолжения
   прогрева и отдельной transition probability.

Для receiver forward-paper допускаются только:

- точная station/date/unit/token identity;
- causal source timestamp и settlement-authorized high-water;
- `$1` fill, minimum order, fee, spread и depth;
- явные peak/cooling/heating признаки;
- дедупликация token exposure между всеми policy mirrors;
- TP25/50/90/HOLD как разные выходы одной позиции;
- оценка результата только по official closeout.

Нужен regression: при exact-generation authorized reached bucket новая строка
`REACHED_BUCKET_RECEIVER` обязана сохранить current bucket, даже если
probability surface ранжирует `next-degree` выше. `NEXT_DEGREE_OVERSHOOT` при
этом по-прежнему обязан получить `causal_heating_not_proven`. Изменение сначала
идёт только в frozen prospective paper/shadow cohort.

## Что остаётся неизвестным

- официальный winner и официальный settlement PnL;
- был ли ранний post-hit source-authority receipt exact-generation GREEN;
- сколько независимых будущих receiver-кейсов повторят after-cost edge;
- была бы цена 6¢ доступна при существенно большем размере.

## Статус

- Physical receiver: `PROVEN`.
- `$1` execution: `PROVEN`.
- Source authority at early cheap window: `UNPROVEN`; late latest receipt GREEN.
- System detection: `PROVEN`.
- System entry: `missed; exact strict cause PARTIAL`.
- Repair: `REACHED_BUCKET_RECEIVER v3`, local forward validation pending.
- Official outcome: `awaiting_official_resolution`.
