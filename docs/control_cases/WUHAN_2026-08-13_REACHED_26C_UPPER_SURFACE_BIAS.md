# Ухань / ZHHH — 2026-08-13, достигнутые 26°C против верхнего смещения модели

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить `YES 26°C` не
дороже 14¢ после того, как ZHHH уже показала максимум 26°C, но до устойчивой
переоценки рынка.

**Вердикт: PARTIAL.** Реальный стакан и временная последовательность доказаны:
после оперативного наблюдения ZHHH с max 26°C существовало короткое окно
`02:10–02:25Z`, в котором `$1` полностью исполнялся по средней цене
`12.38–14¢` и проходил minimum size 5. Однако это наблюдение имело роль
`operational_observation_only`; свежего settlement-authorized receipt в момент
решения не было. В 10:10–10:25 по Уханю день ещё находился в `morning_build`,
а ожидаемый пик был впереди. Поэтому строгий new-money вход не доказан.

Отдельный архитектурный промах доказан: после достигнутых 26°C текущая модель
дала этой корзине лишь `0.0142%`, сосредоточив массу на 29–30°C, и лаборатория
не создала receiver 26°C. Это `missed by calibration/selection logic` для
paper-shadow, но `seen and correctly filtered` для строгого денежного контура.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-78dd19ab-32c1-4948-a6be-13137af14822.png`, SHA256 `546176aa…` | UI около `08:58Z` показывает 26°C 99%, 27°C 2%, 28/30 ниже 1% | Observed / high для UI; не settlement и не fill |
| Follow-up скрин `codex-clipboard-54d13461-5a51-4388-878e-dbf86378451e.png`, SHA256 `12909077…` | UI в `11:19:26Z` показывает 26°C 99.8%, 27°C и нижние корзины ниже 1% | Observed / high для позднего UI; официальный исход всё ещё не доказан |
| Server68 `temperature_ladder_books/books_2026-08-13.jsonl` | Реальные ZHHH books, timestamps, depth, `$1` fills и weather passport | Corroborated / high |
| Server68 `atomic_probability_passport/latest.json` | ZHHH/date/unit identity, running max 26°C и probability surface | Corroborated / high |
| Server68 `weather_source_authority_audit_v1/latest.json` | Operational source не имел права управлять settlement bucket; positive entry forbidden | Corroborated / high |
| Server68 strategy lab / selector state | Взяты/оценивались 29–30°C; receiver 26°C отсутствует | Corroborated / high |
| WU intraday history, полученная позже | Почасовой ряд подтверждает 26°C около 10:00 local | Corroborated post-hoc; не causal для 02:10Z |

Файловое время скрина — `2026-08-13T08:58:16Z`, то есть `16:58:16`
`Asia/Shanghai`. Часовой пояс оси графика Polymarket и точные cursor-times
неизвестны. Частично видимое `+$9…` не используется как доказательство PnL.

## Причинная временная линия

Станция и settlement identity: `ZHHH`, `Asia/Shanghai`, нативная единица `C`,
правило корзины `nearest_integer`.

| UTC / Wuhan | Что было известно тогда | Стакан YES26 | Вывод |
|---|---|---:|---|
| 00:00:55 / 08:00 | current24, max25 | bid8¢ / ask22¢; `$1` = 4.55 shares < min5 | Исполнимость отсутствовала |
| 02:00:28 / 10:00 | WU-fast ZHHH: current25, running max26; источник operational-only | следующий coherent book ещё не зафиксирован | Движение температуры увидено, но settlement authority нет |
| 02:10:42 / 10:10 | max26, current25, `morning_build`, day state `UNSTABLE` | bid9¢ / ask14¢; `$1` avg14¢, 7.14 shares; ask depth `$3925` | Первый доказанный paper-shadow window |
| 02:25:45 / 10:25 | current/max26, прогрев ещё возможен | bid10¢ / ask12¢; `$1` avg12.380952¢, 8.08 shares | Лучшее доказанное post-hit исполнение |
| 03:10:42 / 11:10 | max26 сохраняется | bid55¢ / ask57¢; `$1` < min5 | Дешёвое окно уже закрыто |
| 04:10:40 / 12:10 | рынок устойчиво переоценивает 26 | bid51¢ / ask54¢, глубина обеих сторон | Начало устойчивого движения |
| 04:50:41 / 12:50 | `near_peak` | bid64¢ / ask73¢ | Погодное подтверждение сильнее, но цена хуже |
| 05:50:40 / 13:50 | `past_peak` | bid59¢ / ask87¢ | Поздний строгий тезис уже экономически слаб |
| 08:58 / 16:58 | UI показывает 26°C около99% | screenshot, не book | Постфактум итог рынка |
| 09:49 / 17:49 | Активирована architecture-repair v3 с отдельной `REACHED_BUCKET_RECEIVER` | дешёвое окно уже закончилось | Ремонт не мог причинно создать раннюю запись для этого дня |
| 11:19 / 19:19 | Follow-up UI показывает 26°C 99.8% | screenshot, не book | Усиливает outcome-наблюдение, но не превращает hindsight в fill |
| 11:26 / 19:26 | Source-authority кратко стал GREEN: authorized max26; v3 выбрала reached bucket26 | bid99.7¢, ask отсутствует; `$1` и minimum-size entry не исполнимы | Маршрутизация корзины починена, но сигнал пришёл экономически слишком поздно |
| 11:32 / 19:32 | Следующая генерация снова `NO_EVIDENCE`: receipt не свеж на момент book capture | candidate отсутствует | Осталась межгенерационная нестабильность receipt/book clocks |

Официальный station-day closeout на момент разбора не финализирован.

## Погода и физика

### Что поддерживало 26°C

- Та же станция `ZHHH` оперативно показала running max 26°C.
- Последующие aviation high-water и полученный позже WU hourly history не
  противоречат 26°C.
- Позже температура вернулась к 25°C, а фаза перешла в `past_peak`.

### Что мешало считать ранний вход доказанным

- WU-fast был явно `operational_observation_only` и имел
  `bucket_projection_status=not_permitted`.
- Settlement-authorized max отсутствовал; source authority verdict был
  `NO_EVIDENCE`.
- В 10:10 local модель ожидаемого пика имела p10 `11:24`, p50 `14:00`,
  p90 `15:24`; ещё один или несколько градусов прогрева были физически
  возможны.
- NOAA context был sparse/stale и содержал conflict flags.

Следовательно, погодное преимущество было **частичным**, временное окно для
shadow-теста — **реальным**, а строгая settlement-определённость — отсутствовала.

## Что сделала система

- Основной strict authority guard запретил positive new-money entry — правильно.
- Architecture repair shadow также оставил кейс `NO_EVIDENCE` из-за отсутствия
  central/adaptive receiver и settlement-authorized max.
- Strategy lab не открыл 26°C. Он держал/оценивал только 29°C и 30°C.
- В свежем лабораторном отчёте это четыре уникальные entry-группы (20 строк
  exit-policy): 29°C и три группы 30°C. Их последние доказанные эквивалентные
  marks были `−$1.03549`, `−$1.03550`, `−$0.951962` и `−$0.951962` на `$1`
  группу; официальный settlement ещё отсутствует.
- Текущая probability surface при conditioning floor 26°C дала:
  `P26=0.00014226`, `P27=0.00838314`, `P28=0.11396143`,
  `P29=0.40139056`, `P30=0.37626952`.

Это не отсутствие глаз. Источник, температура и стакан были видимы. Ошибка
возникла в шее между ними: unconditional upper-tail surface не выделила уже
достигнутую центральную корзину как отдельную receiver-гипотезу.

## Проверка подготовленного ремонта

- `REACHED_BUCKET_RECEIVER` v3 активирована в `09:49:24Z`, то есть через
  7 часов 24 минуты после лучшего доказанного post-hit ask и после основного
  движения. Она не имеет права задним числом считаться успешным входом.
- В `11:26Z`, когда exact settlement authority кратко стал GREEN, линия
  действительно выбрала `YES26`, а не 27–30°C. Это **поддерживает routing
  contract**, который отделяет reached bucket от next degree.
- Вход был правильно отклонён: ask отсутствовал, bid был 99.7¢, `$1` не
  исполнялся и after-cost edge отсутствовал.
- Следующая генерация потеряла GREEN из-за
  `intraday_receipt_not_fresh_at_book_capture`. Поэтому repair test status:
  `supported_for_bucket_identity`, но `forward_profitability_unproven` и
  `receipt_book_clock_stability_forward_pending`.

## Сравнение с предыдущими кейсами

Ближайший механизм — Москва 11 августа: достигнутые 26°C, дешёвое исполнимое
окно и выбор более горячей корзины вместо receiver. Шанхай 12 августа и
Сан-Паулу 11 августа показывают положительные reached-bucket/peak-transition
контроли. Стамбул 11 августа — отрицательный контроль: после доказанного 27°C
цена уже была 96¢ и `$1` не проходил minimum size.

В узкой когорте **дешёвых post-hit receiver-кейсов с upper-surface bias** сейчас
`2/2`: Москва и Ухань. В более широкой вручную разобранной когорте достигнутых
корзин `4/5` имели paper-исполнимое окно до финального доминирования; Стамбул —
контрпример. Это ещё не доказательство прибыли, но уже повторяющийся механизм.

## Альтернативные объяснения

1. **«Рынок просто знал результат».** Недостаточно: после max26 ask оставался
   12–14¢, значит рынок ещё оценивал overshoot.
2. **«Надо было обязательно купить 26 сразу после print».** Не доказано:
   settlement authority отсутствовала, а пик ожидался впереди.
3. **«Модель правильно смотрела на 29–30 из-за времени дня».** Частично
   правдоподобно, но `P26=0.014%` после достигнутых 26°C не отражает receiver
   probability и повторяет московский selection gap.
4. **«Скрин доказывает прибыль».** Нет: UI 99% не равен официальному settlement,
   а точный exit book скрином не доказан.

## Чему учим проект

Не менять основную формулу по одному скрину. Добавить отдельную frozen
forward-paper линию `REACHED_BUCKET_RECEIVER`:

- триггер только после same-station high-water;
- `operational-only` разрешает observation/shadow, но не strict money;
- settlement-authorized receipt повышает evidence tier;
- сравнивать receiver, next-degree и upper-tail как взаимоисключающие варианты;
- учитывать local peak window, cooling/heating state, `$1` fill, min size, fee,
  spread и depth;
- дедуплицировать один token exposure между всеми линиями;
- оценивать только по official closeout и отдельно показывать TP25/50/90/HOLD.

## Что остаётся неизвестным

- официальный winner и официальный PnL;
- точный timezone/cursor UI-графика;
- был ли settlement-authorized receipt доступен вне сохранённого контура;
- повторяется ли edge на достаточном независимом forward-наборе.

## Статус

- Strict opportunity: `seen and correctly filtered`.
- Paper-shadow receiver: `missed by calibration/selection logic`.
- Execution: `PROVEN` только для `$1` в коротком окне 02:10–02:25Z.
- Outcome: `awaiting_official_resolution`.
- Repair routing: `supported_for_bucket_identity_but_activated_too_late`.
- Follow-up screenshot captured: `2026-08-13T11:19:26Z`, SHA256 `12909077…`.
