# Карачи / OPKC — 2026-08-17, reached 31°C, minimum-order и ложный rebound 32°C

## Что проверяем

**Утверждение:** действующая система причинно поймала исполнимый paper-вход в
будущую лидер-корзину YES 31°C до её позднего роста к 95%.

**Вердикт: CONTRADICTED для фактического `$1` paper-входа; PARTIAL для
информационного преимущества.** Polymeteo увидел YES31 в трёх причинных
снимках по 28–33¢, но `$1` давал только 3.03–3.57 акции при минимуме 5.
Поэтому ни одного допустимого paper fill не было. Размер около `$1.40–1.65`
principal уже проходил бы minimum order, но такой адаптивный вход фактически
не выполнялся. 31°C пока лишь рыночный лидер на скрине, не официальный исход.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-d31e5894-2bbb-4c7f-99d7-e85c35ea67dd.png`, SHA-256 `8724dac02c88bdd857ac6407443efcbb5525137771f9d997c6b005f2497b0a7b` | 31°C отображается 95%, 32°C 5%; поздняя серия резких взаимных перестановок | Observed / high; не доказывает fill или settlement |
| Повторный скрин `codex-clipboard-3d2e2371-814a-4d65-bbfc-f508e6b27acc.png`, SHA-256 `192981fd7a2691f56c904447589d09d01639c3f371491e71e6016f7891fe2644` | Позднее 31°C укрепился до 99.8%, а 32°C и 33°C упали ниже1%; ложные rebounds не сохранились | Observed / high для UI; official settlement по-прежнему не доказан |
| server68 `station_max_jump_forward_cohort_v1/state.json` | YES31 наблюдался после переходов max 28→29, 29→30 и 30→31 по средним ask 29/28/33¢; все три раза `order_minimum_not_met` | Corroborated / high |
| Те же atomic receipts | На первом снимке bid/ask 27/29¢, ask-depth около `$11,556`; проблема была не в общей ликвидности, а в fixed `$1` против min5 | Corroborated / high |
| server68 WU exact intraday history | OPKC: 29°C в 08:30 local, 30°C в 09:30, 31°C в 11:30 | Settlement-aligned retained source / high; provisional до closeout |
| Cycle6 transition, rotation и pre-rotation lag states | Ни один текущий основной контур не создал OPKC opportunity | Corroborated / high |
| `polymarket_day_ladder_replay_2026-08-17.json` | YES31 ask-series: first 29¢, peak 94¢, latest 93¢; YES32: first 63¢, peak 89¢, latest 11¢ | Market history / high; ask history не доказывает TP-выход по bid |
| `official_weather_closeouts/latest.json` | OPKC `NO_EVIDENCE`, `station_day_registered_closeout_not_due` | Official passport / high |

Файловые времена скринов — `2026-08-17T10:56:54Z` и
`2026-08-17T13:18:08Z`. Часовой пояс шкалы графика и точный cursor отсутствуют.

## Что происходило

Карачи: `Asia/Karachi`, UTC+5.

| UTC / local | Что было известно | Рынок | Действие системы |
|---|---|---|---|
| 03:30 / 08:30 | settlement-station достигла 29°C | в 03:41 YES29 2.07¢, YES30 5.03¢, **YES31 29¢** | paper купил 29/30; YES31 оставил observation: `$1 / 0.29 = 3.45 < 5` |
| 04:30 / 09:30 | станция достигла 30°C | в 04:43 YES30 1.9¢, **YES31 28¢**, YES32 68¢ | paper снова купил YES30; YES31 блокирован min5 |
| 06:30 / 11:30 | станция достигла 31°C; в decision context ещё `COOLING_STARTED`, до p50 peak около 92 минут | в 06:31 **YES31 33¢**, YES32 70¢, YES33 5.56¢ | YES31 снова observation-only; paper купил дешёвый YES33 |
| примерно 09:56–10:26 | 32°C пережил поздний провал и несколько rebound-кандидатов примерно 9.5–25¢ | модельная P32 около47.35% | rotation/pre-hit/reheat корректно не вошли: не было подтверждённой rotation/reheat последовательности и подходящего transition window |
| 10:56 | рыночный лидер31 вырос до95%, 32 остался5% | официальный closeout ещё не due | правильной31 позиции нет; дешёвые соседние ветви остаются отдельным broad shadow risk |
| 13:18 | рыночный лидер31 укрепился до99.8%, 32/33 ниже1% | официальный closeout всё ещё `NO_EVIDENCE/not_due` | прежний вывод усилился; нового входа или нового механизма нет |

## Почему не взяли 31°C

1. **Данные и token identity не потерялись.** Точная OPKC/дата/°C корзина была
   видна в каждом переходе.
2. **Fixed `$1` не соответствовал биржевому minimum.** Для пяти акций по
   28–33¢ требовалось `$1.40–1.65` principal плюс fee.
3. **Broad jump observer распределял деньги по дешёвым соседям.** Он оформил
   29°C, два overlapping входа 30°C и поздний 33°C, но не мог повысить размер
   правильной31.
4. **Cycle6 не получил свой строгий transition/rotation trigger.** Это не
   скрытый reject правильной сделки: opportunity для OPKC в основных states
   отсутствует.
5. **Поздний дешёвый 32°C был опасной ловушкой.** Рынок давал большое
   временное движение, но текущий лидер31 и отсутствие причинного reheat
   подтверждают, что покупать rebound только по графику было бы hindsight.

## Три преимущества

| Edge | Статус | Доказательство | Где сломалось |
|---|---|---|---|
| Weather | partial | точные ступени29→30→31 сохранены | ранний выбор31 при max29 ещё был +2 broad tail, а не доказанный точный selector |
| Timing | partial | YES31 наблюдался по28–33¢ до роста к95% | основной Cycle6 trigger отсутствовал |
| Execution | no для `$1`; partial для adaptive minimum | глубокий ask и min5 известны | фактический paper policy не мог купить 5 акций |

## Что взяли и упустили

- Реальных сделок не было.
- Фактические broad paper entries: YES29, два входа YES30 и YES33. Это
  overlapping риск одного station-day и не складывается с Cycle6.
- YES31 не куплен: `missed by execution policy / selector allocation`.
- Движение31 29¢→94¢ по ask-series существует, но без фактического receipt и
  bid-exit не является realized paper TP.
- Поздний rebound32 правильно не превращён в сделку только из-за красивой
  палки: будущий transient TP и официальный HOLD — разные гипотезы.

## Повторяемость

Learning fingerprint:

- `case_id`: `karachi-2026-08-17-reached-31c-min-order-false-32-rebound`
- `station_icao`: `OPKC`
- `market_date`: `2026-08-17`
- `weather_regime`: multi-degree morning heating / reached31 / late adjacent whipsaw
- `information_trigger`: exact settlement-station steps29→30→31
- `failure_layer`: execution sizing + selector allocation
- `failure_mode`: correct bucket remains observation because fixed stake is below min shares while cheap adjacent tails consume paper capital
- `opportunity_status`: missed by execution policy; official pending
- `weather_edge`: partial
- `timing_edge`: partial
- `execution_edge`: no at `$1`, partial at bounded adaptive size
- `evidence_grade`: partial
- `repair_hypothesis`: bounded min-order-aware receiver sizing after an independently valid selector trigger
- `repair_test_status`: forward_pending

Это повторение механизма Toronto Aug11 и Chengdu Aug11: правильная корзина
видна, но fixed `$1` не покупает минимум5. В узком hand-reviewed min-order
receiver cohort механизм встретился `3/3` (Toronto, Chengdu, Karachi), однако
официальный исход Карачи ещё pending.

Для самого OPKC сохраняется отдельный selector-паттерн: на Aug14 отображаемый
лидер32 отсутствовал среди точных paper captures, Aug15 официальный winner32
не был взят, Aug16 отображаемый лидер32 снова не был точной выбранной
корзиной, Aug17 лидер31 также не куплен. Это `4/4` reviewed OPKC days с
отсутствием точного current/final leader capture, но только Aug15 уже имеет
официальный weather result; знаменатель не доказывает будущую доходность.

## Проверка прежних исправлений

- Station/date/unit/token capture: **SUPPORTED**.
- Minimum-order safeguard: **SUPPORTED, оставить** — он не изобразил
  невозможный `$1` fill.
- Cycle6 rotation/lag coverage: **WEAKENED** — ранней31 opportunity нет.
- Late rebound protection: **SUPPORTED в этом кейсе** — дешёвый32 не был взят
  без подтверждённой причинной rotation/reheat последовательности.
- Adaptive-minimum repair: **не тестировался фактическим входом**.

## Следующий честный тест

Не увеличивать ставку для всех дешёвых tail и не менять текущую когорту.
В отдельной frozen paper-линии на минимум20 независимых station-days:

1. сначала требовать валидный settlement-authorized selector/receiver trigger;
2. если единственный reject — `$1 < order_min_size`, считать минимальный
   exchange-valid размер, но не выше жёсткого cap `$3`;
3. сравнивать fixed `$1` и adaptive minimum как альтернативы, с fees/depth;
4. TP25/50/90, open mark и official HOLD вести раздельно;
5. публиковать результат без крупнейшего winner и winner concentration.

Успех — положительный deduplicated after-cost official/TP результат и без
крупнейшего winner. Если adaptive size лишь увеличивает убыток на соседних
корзинах, гипотезу закрыть.

## Статус

`partial: displayed leader31 / exact bucket observed but not entered / official pending`.
