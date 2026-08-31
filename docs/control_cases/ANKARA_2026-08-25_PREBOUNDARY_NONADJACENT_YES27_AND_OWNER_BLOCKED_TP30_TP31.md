# Анкара / LTAC — 2026-08-25, ошибочный ранний YES27 и два owner-blocked TP

## Короткий вывод

Скрин показывает поздний рыночный консенсус: `30°C` около `99.9%`, остальные
видимые корзины — ниже `1%`. Он не доказывает официальный settlement и сам по
себе не доказывает доступную цену входа.

Server68 восстанавливает более важную картину:

1. До границы ремонта exact-next основная paper-линия при reached `24°C`
   перенесла вероятность следующего градуса на первую доступную корзину
   `YES27°C` и открыла её примерно по `0.273¢`. Это не adjacent `24→25` и
   позиция уже исключена из доказательного PnL.
2. После reached `29°C` правильный `YES30°C` был доступен по `17¢`. Основной
   вход заблокировал уже существующий владелец YES27, но отдельный
   `OWNER_BLOCKED_SHADOW` открыл зеркальную позицию и реализовал TP с
   результатом `+$0.31661471` после комиссий.
3. После reached `30°C` тот же shadow открыл `YES31°C` по `20¢` и реализовал
   TP с результатом `+$0.35853`. Поздний скрин показывает, что YES31 затем
   обнулился: ранний TP и официальный hold — разные стратегии.

Вердикт: **PROVEN для технического дефекта ранней корзины и двух
исполнительных shadow-TP; PARTIAL для weather edge; официальный исход
`NO_EVIDENCE`.**

## Что именно видно на скрине

- рынок: «Самая высокая температура в Анкаре 25 августа?»;
- `30°C` — `99.9%`;
- `26°C or below`, `27°C`, `28°C` — ниже `1%`;
- цена 30°C долго находилась примерно в зоне 15–30%, поздно опускалась почти
  к 5–10%, затем несколькими рывками поднялась к 100%;
- точное время точек графика, bid/ask, глубина и position receipt на скрине
  отсутствуют.

Файл сохранён `2026-08-25T20:55:41Z` (`23:55` Анкара), SHA256:
`2b5ff0e02c3f095dd321eeed2fd583095cc7f0c99a110fe85ae23fbfb3395f4e`.
Это время файла, а не время рыночного скачка.

## Контракт источника

Фактические правила события, полученные Server68, указывают:

- источник resolution: `NOAA WRH`;
- URL: `weather.gov/wrh/timeseries?site=ltac`;
- станция: Esenboğa / `LTAC`;
- поле: `Temp`;
- единица и точность: целые °C;
- завершение: после первой точки следующей даты.

Старый passport при этом указывал WU history / LTAC. Runtime правильно
зафиксировал `source_family_mismatch: WU != NOAA_WRH` и необходимость hard
override. Автоматически извлечённое `INTL` — часть названия аэропорта, а не
другая физическая станция: объявленный ICAO и URL NOAA оба содержат `LTAC`.

Поэтому WU-события ниже являются **FAST/operational evidence**, а не
доказанным официальным settlement. В том же atomic bundle сохранялся NOAA
aviation context, но точное время публикации значения на WRH отдельно не
восстановлено.

## Причинная цепочка

Время: UTC / Анкара (UTC+3).

| Время | Погода и система | Причинный рынок | Результат |
|---|---|---|---|
| 06:57:48 / 09:57:48 | FAST WU reached24; atomic book 06:58:05 | ошибочно выбран не adjacent `YES27`: ask `0.1¢`, $1 VWAP `0.272789¢`, 366.584 shares, min5, tick0.1¢ | основной paper owner открыл YES27; это pre-repair diagnostic |
| 09:26:09 / 12:26:09 | установлена exact-next adjacency boundary | отсутствующий `YES25` теперь обязан дать `EXACT_NEXT_MARKET_MISSING` | новый такой перенос запрещён; старую позицию не переписывали |
| 10:27:34 / 13:27:34 | FAST WU reached29; aviation high-water в causal bundle ещё `27°C` | book 10:38:17: `YES30` bid/ask `12/17¢`, ask depth `$904.45`, bid depth `$66.44`, 5.882353 shares за $1, min5, tick1¢ | FULL `80.46%`, SIMPLE `83.52%`; основной вход owner-blocked; shadow открыт |
| 11:43:01 / 14:43:01 | официальное завершение дня ещё неизвестно | `YES30` executable bid `24¢` | shadow TP: `+$0.31661471` после entry/exit fees |
| 12:20:00 / 15:20:00 | WU intraday и NOAA aviation наблюдают `30°C`; aviation first-seen 12:28:32 | — | подтверждение физического 30°C same-station context; не final WRH closeout |
| 12:27:30 / 15:27:30 | FAST reached30; atomic book 12:34:04 | `YES31` bid/ask `16/20¢`, ask depth `$5195.97`, bid depth `$51.00`, 5 shares за $1, min5, tick1¢ | FULL `47.87%`, SIMPLE `48.76%`; owner-blocked shadow открыт |
| 13:03:52 / 16:03:52 | день ещё не закрыт | `YES31` executable bid `29¢` | shadow TP: `+$0.35853` после комиссий |
| поздний скрин | рынок почти уверен в 30°C | YES31 ниже1% | TP31 уже реализован раньше; hold31 выглядел бы проигравшим |

Обе shadow-позиции использовали точные station/date/generation/token и
сохранённый causal book; fallback на соседний или поздний token не применялся.

## Почему основа взяла неправильный YES27

На рынке не было отдельной корзины `25°C`: нижний хвост заканчивался на
`26°C or below`, а первая точная корзина была `27°C`. Старый downstream
проверял token и книгу, но не доказывал числовую смежность корзины. Поэтому
вероятность `P(reached+1)` для `24→25` попала в `YES27`.

Это тот же класс дефекта, который ранее был найден на Амстердаме. Анкарская
позиция создана в 06:58Z, а repair boundary была поставлена только в 09:26Z.
Следовательно это **не откат ремонта**. Позиция уже находится в
`transition_v2_paper_proof_exclusions_v1` с причиной
`PNEXT_TARGET_NOT_ADJACENT`; PnL и lifecycle задним числом не изменялись.

## Что с хорошей возможностью YES30

Она была реальной в смысле книги:

- точный token YES30;
- двусторонний causal snapshot `12/17¢`;
- верхний ask 14 shares, поэтому $1 полностью исполнялся;
- min order 5 shares выполнен;
- комиссия сохранена (`$0.0415` на входе);
- через 64 минуты существовал исполнимый bid 24¢ и заранее заданный TP25.

Но weather edge нужно маркировать осторожно. Сигналом был FAST WU `29°C`,
тогда как NOAA aviation context ещё держал максимум `27°C`; официальная
линия позднее напечатала сразу `30°C`. Это полезный pre-boundary пример для
FAST/CONTROL эксперимента, но не его forward-доказательство и не разрешение
основной стратегии использовать WU вместо NOAA.

## Что с YES31

YES31 не стал поздним победителем на скрине, однако shadow не держал его до
settlement. Покупка по 20¢ и продажа по исполнимому bid 29¢ дала
`+$0.35853`. Это доказывает корректную механику entry/TP, но не доказывает,
что `P(31)` была хорошо откалибрована. Напротив, официальный итог 30°C, если
он подтвердится, станет отрицательной строкой для hold/calibration.

## Что уже исправлено и что ещё проверять

Уже исправлено:

- после `2026-08-25T09:26:09Z` не-adjacent корзина не может стать exact-next;
- старый YES27 исключён из доказательного PnL, но не переписан;
- owner-blocked shadow независимо сохранил обе поздние альтернативы и TP;
- live/orders/risk/Telegram не менялись.

Ещё не доказано:

- официальный NOAA WRH максимум и settlement;
- преимущество FAST на серии независимых station-day;
- что event-specific NOAA authority проходит весь новый forward path без WU
  в роли authoritative;
- что замена единственного владельца лучше one-owner политики после fees на
  достаточной выборке.

## Связь с прошлым случаем Анкары

11 августа price-recheck эксперимент поймал reached receiver YES32 около
17.14¢ и реализовал TP `+$0.30537`. 25 августа owner-blocked shadow снова
поймал следующий градус YES30 по 17¢ и реализовал TP `+$0.31661`.

Это `2/2` разобранных анкарских случая с экспериментальным TP, но выборка
слишком мала, источники на входе имели provisional/authority риск, а серии
официальных исходов нет. Это обещающий повторяющийся механизм, не
доказательство прибыльной стратегии.

## Learning fingerprint

- `case_id`: `ankara-2026-08-25-preboundary-nonadjacent-yes27-owner-blocked-tp30-tp31`
- `weather_regime`: steady heating / FAST intermediate step / later peak lock
- `information_trigger`: WU FAST reached29 then reached30
- `failure_layer`: pre-boundary exact-next semantics plus single owner
- `failure_mode`: non-adjacent YES27 occupied station-day owner
- `opportunity_status`: two later alternatives captured by owner-blocked shadow
- `weather_edge`: partial, source-family authority unresolved at decision time
- `timing_edge`: yes for shadow TP30/TP31
- `execution_edge`: yes for retained $1 books
- `official_outcome`: pending
- `repair_test_status`: adjacency repair already active after bad entry; owner shadow worked

## Следующий честный тест

Не менять модель по Анкаре. Дождаться официального NOAA closeout и продолжать
две уже отделённые forward-проверки:

1. source-divergence FAST/CONTROL — измерять WU против exact NOAA same-station;
2. owner-blocked shadow — сравнивать первый owner с поздними adjacent cards на
   независимых station-day.

Основной критерий — серия, где provider/station/unit/date доказаны до решения,
а entry, TP и official settlement считаются раздельно.

## Итоговый статус

`PREBOUNDARY DEFECT PROVEN / TWO SHADOW TP PROVEN / OFFICIAL OUTCOME PENDING`.
