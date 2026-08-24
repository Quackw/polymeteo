# Сеул / RKSI — 2026-08-22, ранний YES28 после freeze и пропущенный исполнимый выход

## Что проверяем

**Утверждение:** после границы, которая должна была оставить ранние производные
линии без экономических полномочий, Polymeteo больше не создаёт раннюю бумажную
позицию по Сеулу до обычного окна прогрева.

**Вердикт: ОПРОВЕРГНУТО в широком смысле.** Узкий freeze действительно закрыл
`EXPERIMENTAL_PRE_HIT_NEXT_YES` и `PRE_HIT_NEXT_BUCKET_NO`, но не буквальную
legacy-стратегию `EARLY_FORECAST_VALUE`. Она открыла `YES28` в 00:26:51 по
Сеулу, через 2ч44м после boundary и более чем за десять часов до p10 обычного
окна прогрева.

Это не доказывает, что сам ранний прогноз бесполезен: позднее у YES28 был
исполняемый bid 54¢. Но позиция была открыта как `HOLD_TO_SETTLEMENT`, поэтому
этот выход не стал реализованным TP. Предварительная внутридневная история и
пользовательские скрины указывают на максимум 27°C; официальный closeout ещё
не наступил.

## Доказательства

- Пользовательский общий скрин: 27°C отображается 100%, остальные показанные
  корзины ниже 1%; линия 27°C поднялась поздно к 100%.
- Пользовательский скрин YES28: цена поднималась примерно до 50–55%, затем
  упала к 0%. График не доказывает bid, fill или официальный settlement.
- WU fast current `RKSI:9:KR`: 27°C наблюдались в 00:02:40 local и были
  сохранены в 00:05:39, до бумажного входа.
- Same-station NOAA/RKSI: 27°C в 00:00 local; при карточке входа current/max
  были 27/27°C, ветер 4 kt, ясно, точка росы 24°C.
- Причинная карточка `cb8878b4-871e-4cff-85ad-beb5ac32db4c`: решение
  00:26:51 local, фаза `BEFORE_EXPECTED_WINDOW`, до p10 оставалось 602 минуты,
  погодный вердикт `UNCERTAIN`.
- Сырые IFS/AIFS значения давали среднее 26.671°C, но run-matched
  калиброванное распределение имело mean true Tmax 28.253°C и назначило:
  P27=13.728664%, P28=36.989094%, P29=31.525124%.
- YES28 causal book в 00:26:08: bid/ask 31/32¢, spread 1¢, bid depth $316.026,
  ask depth $11,533.3242. Доступность входа доказана.
- После minimum-order normalization позиция получила 5 shares, principal
  $1.60, entry fee $0.0544, total cost $1.6544. Стратегия:
  `EARLY_FORECAST_VALUE`, execution mode: `HOLD_TO_SETTLEMENT`.
- В 11:15:55 local причинный стакан YES28 имел bid 54¢ и bid depth $166.3034.
  Это доказывает исполнимое положительное окно, но не реализованный выход.
- Portfolio journal содержит только `EXPERIMENTAL_POSITION_OPENED`; TP/close
  для этой позиции нет. Текущий state оставляет её `OPEN`, latest mark:
  `NO_EVIDENCE / missing_bid`.
- Предварительная строгая WU intraday история содержит максимум 27°C;
  `official_weather_closeouts` для `RKSI|2026-08-22` всё ещё
  `station_day_registered_closeout_not_due`.
- В station-max-jump atomic requests, Transition V2 FULL/SIMPLIFIED,
  calibration edge, Edge Receipt/canonical ledger и arbiter нет строки
  `RKSI|2026-08-22`. Новая V2 позиция не создавалась.

## Что происходило с погодой

День начался необычно тепло: 27°C уже в местную полночь. После этого RKSI
снизился до 26°C, затем до 25°C, утром ненадолго вернулся к 27°C и после
полудня опустился к 22–23°C. Это больше похоже на перенесённый через полночь
тёплый максимум с последующим охлаждением, чем на обычный утренний разгон к
новой верхней ступени.

В момент входа этого будущего охлаждения ещё нельзя было знать. Однако было
известно другое: новый локальный день только начался, 27°C уже достигнуты,
прогрев ещё не подтверждён, до обычного окна оставалось более десяти часов, а
вердикт был `UNCERTAIN`. Поэтому открытие экономического владельца основывалось
на терминальном прогнозном распределении, а не на подтверждённом переходе
27→28.

## Почему модель выбрала YES28

`EARLY_FORECAST_VALUE` выбирал самый вероятный градус по погодной поверхности,
не по дешёвой цене. После калибровки самым вероятным оказался 28°C — 36.99%
против ask 32¢. Исходный расчёт видел небольшой положительный expected hold
PnL. Затем minimum-order normalization увеличил позицию до пяти shares.

Ключевой архитектурный разрыв: V2-контракт уже возвращал для
`EARLY_FORECAST_VALUE` только `OBSERVATION_ONLY`, но legacy experimental owner
считал `forecast_only_requires_causal_forward_calibration` допустимым
исследовательским пробелом и всё ещё создавал paper position. Узкий Seoul
freeze отключил две производные стратегии, но не эту буквальную стратегию.

## Три преимущества

| Часть | Оценка | Доказательство | Точка сбоя |
|---|---|---|---|
| Понимание погоды | частично | station/max27 и прогнозная поверхность сохранены | не распознан режим тёплой полуночи с последующим охлаждением |
| Выбор момента | нет | вход до p10 на 602 минуты, verdict UNCERTAIN | ранний forecast получил экономического owner |
| Исполнение входа | да | 32¢ ask, полная глубина, 5 shares после normalization | небольшой gross edge не был отдельной forward cohort |
| Сопровождение | нет | поздний bid54¢ с глубиной $166.30 | HOLD_TO_SETTLEMENT не использовал исполнимое TP-окно |

## Сверка контуров

Проверены шесть именованных поверхностей; полная вселенная старых лабораторий
не доказана.

| Контур | Сторона/корзина | Действие | Статус |
|---|---|---|---|
| legacy operator portfolio | YES28 | entry 32¢, 5 shares | OPEN / HOLD_TO_SETTLEMENT |
| station-max-jump atomic | — | нет request на local date | начальный max27 не стал jump-пакетом |
| Transition V2 FULL/SIMPLIFIED | — | строк нет | economic entry отсутствует |
| calibration edge/latency | — | строк нет | не оценивал этот station-day |
| Edge Receipt/canonical ledger | — | receipt отсутствует | causal lifecycle неполный |
| arbiter/dedup | — | нового owner нет | legacy owner вне новой V2 boundary |

Противоположной бумажной позиции в проверенных поверхностях не найдено.
Overlapping PnL не складывается.

## Связь с прошлыми случаями

- `seoul-2026-08-11-source-lag-upper-bias-33c`: верхняя корзина была
  переоценена относительно будущего лидера.
- `seoul-2026-08-21-early-no27-loss-late-no28-success`: ранний экономический
  владелец был неблагоприятен, поздняя reached/post-peak линия — полезна.
- 22 августа — третий подробно разобранный RKSI день с проблемой раннего или
  верхнего экономического решения, но точный механизм новый: буквальный
  `EARLY_FORECAST_VALUE` остался за пределами узкого freeze.

Это усиливает общий повторяющийся паттерн, но не доказывает прибыльность или
убыточность новой Transition V2: она здесь не торговала.

## Проверка прежнего исправления

- Узкое утверждение «две производные стратегии отключены» не опровергнуто.
- Широкое утверждение «ранний градус больше не создаёт новую бумажную
  позицию» — опровергнуто входом после boundary.
- V2 contract сохранил правильное `OBSERVATION_ONLY`, но не владел legacy
  operator path. Значит, архитектурная граница не была единой.

## Следующий честный тест

Отдельным техническим ремонтом, без изменения формулы, цены, bucket или TP:

1. запретить буквальному `EARLY_FORECAST_VALUE` создавать нового legacy
   economic owner после новой boundary;
2. оставить его карточку, probability surface, книгу и MFE/MAE read-only;
3. не закрывать и не переписывать существующий YES28 задним числом;
4. проверить два новых station-day: карточка сохраняется, новых ранних
   позиций/owners/actions = 0;
5. reached/exact-next и Transition V2 остаются отдельными и неизменными;
6. если ранний прогноз позднее исследуется как гибрид — только в новой
   forward-only cohort с отдельной политикой выхода.

## Learning fingerprint

- `case_id`: `seoul-2026-08-22-early-yes28-after-freeze-missed-executable-exit`
- `station_icao`: `RKSI`
- `market_date`: `2026-08-22`
- `weather_regime`: warm-midnight carryover / coastal cooling after early max
- `information_trigger`: local-day max27 at midnight; calibrated terminal mode28
- `failure_layer`: owner boundary + lifecycle
- `failure_mode`: literal EARLY_FORECAST_VALUE escaped narrow freeze; HOLD missed bid54
- `opportunity_status`: entry and favorable executable bid proven; no realized exit; official pending
- `weather_edge`: terminal28 contradicted by provisional max27
- `timing_edge`: no, entry 602 minutes before p10 with UNCERTAIN verdict
- `execution_edge`: entry and intermediate exit executable
- `economic_conflict`: no opposite owner found; legacy owner outside V2 boundary
- `repair_hypothesis`: one economic boundary for every early strategy; preserve read-only MFE/MAE
- `repair_test_status`: forward_pending
- `evidence_grade`: causal entry/exit window proven; official outcome pending

## Статус

`early owner boundary contradicted / executable favorable window proven / realized TP absent / official settlement pending`.

Screenshot SHA-256:

- `b88ae8fa5eb45ee18bc05d0e4f0b87e449c89ef0d65313ff015a6ea01cae7d28`
- `cd43fb04c649fbfd82e9f057e799ccca3148cfb2e86721b6a352422b15265093`
