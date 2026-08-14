# Шанхай / ZSPD — 2026-08-13, достигнутые 29°C и проигравшие 30–31°C

## Что проверяем

**Утверждение:** Polymeteo снова пропустил дешёвую победившую корзину 29°C,
потому что probability surface предпочла 30–31°C; установленный
`REACHED_BUCKET_RECEIVER v3` должен был исправить этот промах.

**Вердикт: CONTRADICTED для дешёвого причинного входа 29°C; PROVEN для
upper-bucket selection defect.** Когда settlement-authorized источник впервые
доказал max29, YES29 уже имел bid/ask `88/91¢`. `$1` исполнялся, но давал лишь
1.10 shares и не проходил exchange minimum 5. При минимально допустимых пяти
shares требовалось примерно `$4.57` с комиссией, а внутренняя вероятность
модели была лишь `22.03%` против ask `91%`. Поэтому после всех известных данных
вход в 29°C не имел положительного ex-ante edge.

Архитектурная ошибка при этом реальна: в той же генерации модель дала
`P30=47.12%` и `P31=24.85%`, старый observer признал YES30 по 10¢ `PROVEN`, а
reprice-лаборатория за день создала шесть уникальных paper entry-групп только
на 30–31°C и ни одной на 29°C. Их последний доказанный суммарный mark по одной
позиции на entry-group равен примерно `−$6.04` при шести условных долларах
входного cash. Официальный settlement ещё не закрыт, поэтому это mark, не
реализованный или официальный PnL.

Новый `REACHED_BUCKET_RECEIVER v3` действительно сохраняет достигнутую 29°C,
но был активирован в `09:49Z`, спустя несколько часов после переоценки. Его
первый exact-generation receipt для Шанхая появился в `10:30Z` при ask
`99.9¢`, поэтому кейс не доказывает, что ремонт поймал движение. Он доказывает
только правильную маршрутизацию текущей корзины и корректный отказ от
безвыгодного позднего входа.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-0f28acca-45ac-4637-9588-e56fca92d766.png`, SHA256 `ece9269d…` | UI около `10:58Z`: 29°C 99.8%, 30°C и видимые нижние корзины ниже 1% | Observed / high для UI; не settlement и не fill |
| Atomic archive generation `e3032f5a…`, capture `05:40:58Z` | Exact station/date/unit, fresh settlement receipt max29, complete surface и книги 29/30/31 | Corroborated / high |
| Architecture observer v2 daily journal | В первой authorized генерации выбраны central/overshoot30, reached29 отдельной линией не существовала | Corroborated / high |
| Architecture observer v3 journal + activation boundary | После ремонта отдельная `REACHED_BUCKET_RECEIVER` сохраняет 29, но только при ask99.9¢ | Corroborated / high |
| Reprice strategy lab state | Шесть уникальных entry-групп 30/31, 30 policy mirrors, ни одной позиции 29 | Corroborated / high |
| Official weather closeout `10:52Z` | ZSPD 13 Aug всё ещё `station_day_registered_closeout_not_due` | Corroborated / high |

Файловое время скрина — `2026-08-13T10:58:28Z`, или `18:58:28`
`Asia/Shanghai`. Точное время оси Polymarket и cursor-times неизвестны.

## Причинная временная линия

Контракт: `ZSPD`, `Asia/Shanghai`, Celsius, `nearest_integer`, exact bucket29.

| UTC / Shanghai | Что было известно тогда | Стакан | Действие системы | Вывод |
|---|---|---:|---|---|
| До 05:32 / до 13:32 | График показывает конкуренцию 29/30, но exact cursor time неизвестен | Ранние цены из скрина не считаются fill | Surface и старые стратегии смотрят выше | Нельзя задним числом приписать дешёвый receiver |
| 05:32:26 / 13:32 | Settlement source ZSPD уже содержит max29 | Следующая coherent capture ещё не завершена | Source fact получен | Первый причинный weather proof |
| 05:40:44–58 / 13:40 | max29 PROVEN; `EXPECTED_PEAK_WINDOW`, `HEATING_CONTINUES`; P29=22.03%, P30=47.12%, P31=24.85% | YES29 bid/ask `88/91¢`, `$1` fill 91¢ =1.10 shares < min5; YES30 bid/ask `6.7/10¢` | v2 central/overshoot/adaptive выбирают 30; status PROVEN | Архитектура игнорирует reached29, но 29 уже не value entry |
| 06:15 / 14:15 | max29 сохраняется; фаза AFTER_EXPECTED_WINDOW | YES29 `92/97¢`; YES30 `3.3/9¢` | central переключается на29, overshoot30 блокируется без causal heating | Дешёвого receiver уже нет |
| 06:25 / 14:25 | Surface всё ещё верхняя | YES30 avg3.925¢; YES31 avg1.17048¢ | Новые MODEL_REVISION / PRICE_RECHECK / TOP2 entry-groups | Три поздних upper entries становятся почти полными потерями |
| 07:50+ / 15:50+ | `COOLING_STARTED`, max29 | YES29 около99.8¢; 30 около0.4–0.8¢ | 29 не покупается из-за цены/minimum; 30 блокируется heating gate | Поздняя защита работает |
| 09:49 / 17:49 | Activation boundary v3 | рынок уже почти определился | Включена отдельная reached line | Слишком поздно кредитовать ей движение |
| 10:30 / 18:30 | Exact-generation authority снова GREEN, max29 | YES29 bid/ask `99.8/99.9¢` | `REACHED_BUCKET_RECEIVER` пишет 29, но NO_EVIDENCE по edge/minimum | Routing repair работает; entry правильно отсутствует |
| 10:58 / 18:58 | UI 29°C 99.8% | screenshot only | — | Наблюдаемый рыночный итог, не settlement |

## Что реально взяла система

Reprice lab имеет 30 активных policy rows, но это не 30 независимых сделок.
После дедупликации по `entry_group_id` остаются шесть `$1` paper-групп:

1. `RUN_CONSENSUS_PERSISTENCE` YES30, avg14¢;
2. `EARLY_RUN_MATCHED` YES31, avg3.225806¢;
3. `PERSISTENT_VALUE_TOP2` YES30, avg10¢;
4. `MODEL_REVISION` YES30, avg3.925032¢;
5. `PRICE_RECHECK_MODAL_NEXT` YES30, avg3.925032¢;
6. `PERSISTENT_VALUE_TOP2` YES31, avg1.17048¢.

Последние доказанные marks одной позиции на группу суммарно дают
`−$6.041859`. Максимальные когда-либо доказанные выходы по тем же группам
суммарно были `−$2.52606`: ни одна группа не достигла прибыльного TP.
Некоторые группы используют тот же token и время, поэтому это результат
исследовательских линий, а не рекомендуемый аддитивный реальный портфель.

## Почему 29°C не следовало покупать по первому строгому receipt

- Ask 91¢ против model probability 22.03% — сильный отрицательный expected edge.
- `$1` давал 1.10 shares и нарушал minimum 5 shares.
- Minimum-size вход: 5 shares ×91¢ = `$4.55`; taker fee около `$0.02048`;
  даже если 29 официально выиграет, максимум hold PnL около `+$0.4295`.
- Этот небольшой потенциальный payout известен только при будущем исходе и не
  оправдывает ex-ante цену, когда модель ещё ожидала дальнейший нагрев.

Значит скрин похож на красивый пропуск, но causal replay превращает его в
**правильно пропущенный дорогой receiver** и одновременно в **неправильно
взятый дешёвый overshoot**.

## Почему верхняя архитектура ошиблась

1. После conditioning floor29 probability surface оставила 74.12% на 30°C и
   выше, а достигнутой корзине дала 22.03%.
2. v2 `CENTRAL_RECEIVER` мог выбирать между current и next по внутренней
   вероятности, поэтому роль receiver фактически подменялась overshoot30.
3. `HEATING_CONTINUES` в 05:40 разрешил CONDITIONAL_OVERSHOOT30, но дальнейшего
   high-water не произошло; один такой кейс пока лишь отрицательный sample,
   не основание переписывать порог.
4. Старые стратегии независимо повторяли один верхний тезис, создавая
   коррелированные entry-группы на тех же 30/31 tokens.

## Три преимущества

| Edge | Оценка | Причина |
|---|---|---|
| Weather | **yes для identity/max; no для value** | max29 был settlement-authorized, но surface ещё ожидала overshoot |
| Timing | **mixed** | 05:40 heating supported overshoot; к 06:15 фаза уже after-window, затем cooling |
| Execution | **no для `$1` 29; yes технически для minimum-size** | 91¢ не проходил min5 при `$1`; пять shares исполнимы, но без ex-ante edge |

## Связь с предыдущими случаями

- **Шанхай 12 Aug:** reached27 был причинно куплен по1.07¢, но поздний upper29
  проиграл. Положительный контроль того, как выглядит настоящий cheap receiver.
- **Ухань 13 Aug:** reached26 имел дешёвое окно, но не имел settlement authority;
  shadow receiver был пропущен.
- **Манила 13 Aug:** reached28 имел post-hit книги5.3–7¢, однако exact-generation
  authority раннего окна не доказан; именно он мотивировал v3.
- **Стамбул 11 Aug:** подтверждение reached bucket пришло при слишком высокой
  цене; Шанхай13 является ещё одним дорогим отрицательным контролем.

Learning fingerprint:

- `case_id`: `shanghai-2026-08-13-reached-29c-late-receiver-upper-losses`
- `station_icao`: `ZSPD`
- `market_date`: `2026-08-13`
- `failure_layer`: strategy selection / upper probability calibration
- `failure_mode`: reached bucket separated too late; correlated upper entries
- `opportunity_status`: correctly filtered receiver / captured adverse overshoot
- `repair_hypothesis`: `REACHED_BUCKET_RECEIVER_V3`
- `repair_test_status`: `runtime_supported_but_too_late_for_move`

## Проверка ремонта

- Exact station/date/unit, settlement authority, same-generation archive и
  completion chain: **supported**.
- `REACHED_BUCKET_RECEIVER v3` сохраняет current29, хотя P30 выше: **supported**.
- Receiver создаёт прибыльную/исполнимую paper-позицию: **not supported in this
  case**, потому что цена99.9¢ после активации и 91¢ при первом causal receipt.
- `CONDITIONAL_OVERSHOOT` прибыльна: **negative forward sample**; продолжать
  считать отдельно, не ослаблять и не продвигать по этому кейсу.
- Official outcome/PnL: **pending**.

## Следующий честный тест

1. Не менять основную формулу по этому скрину.
2. Оставить v3 frozen и на каждом новом exact-generation receipt одновременно
   сохранять reached, next и upper-tail с after-cost/minimum-size economics.
3. Отдельно считать `receiver already expensive` как правильный пропуск, чтобы
   не смешивать его с Манилой/Уханем.
4. Дедуплицировать одинаковые token/time entry-группы при итоговой оценке.
5. После official closeout записать результат шести upper entry-групп и
   сравнить с reached control; promotion только после независимой forward-когорты.

## Статус

`PROVEN upper-selection defect / receiver not a cheap causal opportunity / v3 routing runtime-supported but late / official pending`.
