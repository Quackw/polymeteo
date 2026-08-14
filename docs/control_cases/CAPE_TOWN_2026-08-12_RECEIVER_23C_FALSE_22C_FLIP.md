# Кейптаун / FACT — 2026-08-12, receiver 23°C и ложный переворот в 22°C

## Что проверяем

**Claim under test:** могла ли исправленная архитектура причинно выбрать `YES
23°C` до финальной вертикальной переоценки и был ли поздний скачок `YES 22°C`
реально исполнимым, а не только линией на скриншоте.

**Вердикт: PROVEN для обнаружения и исполнимости receiver 23°C; PARTIAL для
денежного результата.** Новый `weather_architecture_repair_shadow_v1` после
активации сохранил `PROVEN`-receipt на `YES 23°C` по `$1` VWAP `17¢`, когда
точная FACT уже показывала running max `23°C`, а рынок ещё давал bid/ask
`8/17¢`. Через 55 минут реальный bid стал `98¢`. Однако observer остаётся
`monetary_permission=false`: позиции, ордера и реализованной прибыли не было.

Одновременно старый jump-контур раньше смоделировал upper `YES 24°C` по `18¢`,
пока timing ещё говорил `HEATING_CONTINUES`. Новый repair-контур уже после
окна правильно отказался от 24°C по причине `causal_heating_not_proven`.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `f3d5036f...60fa` | 23°C отображается около 99%; 24°C около2%; поздний ложный обвал 23 и вертикальный lock | Screenshot / medium; точный cursor отсутствует |
| Screenshot SHA256 `597fa5c5...19c` | YES22 реально ходил примерно 20→85→0%, в конце ask0.1¢ | Screenshot / medium |
| `temperature_ladder_books/books_2026-08-12.jsonl` | Пятиминутные реальные bid/ask для YES/NO22 и YES23; движение22 было исполнимым | Primary book journal / high |
| `station_max_jump_forward_cohort_v1/observations_2026-08-12.jsonl` | Шаги FACT 20→21→22→23; ранние книги, phase/timing и старый выбор24 | Frozen forward observations / high |
| `weather_architecture_repair_shadow_v1/observations_2026-08-12.jsonl` | Новый receiver23, adaptive minimum, запрет overshoot24, fees/minimum-order | Frozen forward repair evidence / high |
| `station_jump_transition_lifecycle_v1/state.json` | Lifecycle держал ранний YES17; поздние candidates были отклонены из-за одного station-day slot | Paper lifecycle / high |
| `official_weather_closeouts/latest.json` | На момент разбора официального closeout FACT/2026-08-12 ещё нет | Official closeout surface / high |

## Что происходило

В таблице Cape Town local = UTC+2.

| UTC / local | Что было известно | Реальный рынок | Что сделала система |
|---|---|---|---|
| 09:52 / 11:52 | FACT max21°C, heating limited, peak впереди | YES22 avg41¢; YES23 avg46¢ | оба заблокированы: `$1` не даёт minimum5 shares |
| 10:22–10:32 / 12:22–12:32 | FACT достигла22°C; `EXPECTED_PEAK_WINDOW`, `HEATING_CONTINUES` | YES22 bid/ask35/45¢; YES23 39/45¢; YES24 9/15¢ | старый control открыл upper YES24; lifecycle не открыл его из-за уже занятого slot |
| 11:22–11:24 / 13:22–13:24 | FACT достигла23°C, до timing p50 оставалось6 минут | YES23 bid/ask61/65¢; YES24 12/18¢ | старая phase-terminal формула выбрала24; receiver23 не прошёл minimum order |
| 12:05–13:30 / 14:05–15:30 | рынок ошибочно держит YES22 примерно75–90¢, хотя FACT уже достигла23 | в13:15 YES22 bid/ask83/89¢, NO22 11/17¢; YES23 8/17¢ | старый writer не переоценивает lower-bucket complement; новая архитектура ещё не сделала денежную позицию |
| 13:15:28 / 15:15:28 | exact max23, `AFTER_EXPECTED_WINDOW`, `COOLING_STARTED` | YES23 bid/ask8/17¢; `$1`=5.882 shares, min5, fee4.15¢ | **CENTRAL_RECEIVER и ADAPTIVE_MINIMUM_RECEIVER = PROVEN**; YES24 отклонён `causal_heating_not_proven` |
| 13:30 / 15:30 | max23 сохраняется, heating limited | YES23 bid/ask11/18¢ | receiver всё ещё PROVEN |
| 13:40 / 15:40 | max23 сохраняется | YES23 15/24¢ | fixed `$1` уже ниже min5, но adaptive 5 shares за `$1.20` = PROVEN |
| 14:00–14:15 / 16:00–16:15 | рынок догоняет source | YES23 ask90→99¢, bid98→96¢; NO22 bid99.9¢ | движение доказано; официальный settlement всё ещё pending |

## Деньги — что честно можно посчитать

Это **не фактическая сделка**, а bounded executable paper counterfactual.

### Receiver YES23

- entry в 13:15:28Z: principal `$1`, 5.88235294 shares по17¢;
- entry fee `$0.04150`, total cost `$1.04150`;
- proven exit book в14:10:30Z: bid98¢;
- exit fee `$0.00576`, net proceeds `$5.75895`;
- after-cost mark: **`+$4.71745`**, ROI около **`+452.9%`**.

Если рынок официально выплатит YES23, hold PnL будет примерно `+$4.84085`, но
до официального closeout это не realised PnL.

### Физически заблокированный NO22

После доказанного max23 точная корзина22 уже не может выиграть без исправления
самого source receipt. В13:15:28Z реальный NO22 был bid/ask11/17¢ и давал тот
же fully executable `$1`/5.882 shares. В14:10 bid стал99.9¢. After-cost
counterfactual mark: **`+$4.83468`**. Система его не сформировала, потому что
текущая архитектура умеет выбирать receiver и upper overshoot, но не создаёт
`NO` на точную нижнюю корзину после доказанного более высокого maximum.

## Почему это «снова Кейптаун»

Кейптаун уже входил в cohort station-max jumps: город регулярно создаёт
быстрые price transfers после нового high-water. Новый случай не повторяет
старую ошибку целиком:

1. capture/source/books сработали;
2. новый receiver действительно выбрал правильный 23°C;
3. новый overshoot guard правильно не купил24°C после cooling;
4. но сигнал остался observation-only;
5. отдельный физически заблокированный `NO22` всё ещё отсутствует;
6. старый lifecycle застрял в раннем YES17 и не умеет заменить его новым
   доказанным receiver.

## Три преимущества

| Edge | Есть? | Доказательство | Остаточный разрыв |
|---|---|---|---|
| Weather | **yes** | exact FACT running max23 | официальный closeout pending |
| Timing | **yes** | repair receipt за55 минут до bid98 | observer активировался поздно и не создаёт position |
| Execution | **yes** | two-sided books, min5 выполнен, fees сохранены | только counterfactual, не actual paper fill |

## Связь с прошлыми случаями

- **Toronto29:** тот же receiver gap, но там `$1` был неисполняем из-за min5;
  в Кейптауне17¢ уже даёт5.882 shares, поэтому execution полностью доказан.
- **Helsinki18:** достигнутая центральная корзина против ложного upper move;
  здесь ложным стал lower22, хотя max23 уже физически исключил его.
- **Moscow26:** правильная reached receiver после price transfer; Кейптаун
  впервые forward-поддерживает новый architecture repair observer.
- **San Francisco72:** market overshoot был исполнимым, но физически неверным;
  Cape Town22 усиливает вывод, что графический spike нельзя трактовать как YES
  opportunity без source lock.

## Learning fingerprint

- `case_id`: `cape-town-2026-08-12-receiver-23c-false-22c-flip`
- `station_icao`: `FACT`
- `weather_regime`: multi-degree heating → expected peak → cooling/limited heat
- `information_trigger`: exact FACT max23 plus after-window cooling verdict
- `failure_layer`: portfolio/lifecycle promotion + missing lower-bucket complement
- `failure_mode`: correct receiver remains observation-only; lifecycle retains
  obsolete early slot; no `NO lower exact bucket` after higher proven maximum
- `opportunity_status`: executable forward counterfactual, no actual position
- `weather_edge`: yes
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for source/books/receipts; official outcome pending
- `repair_hypothesis`: visible bounded paper position for proven receiver plus
  deduplicated `LOWER_BUCKET_PHYSICAL_NO` and lifecycle replacement
- `repair_test_status`: `forward_supported_one_case`

## Следующий честный тест

1. Не менять формулу receiver: она в этом кейсе сработала.
2. Добавить paper-only `LOWER_BUCKET_PHYSICAL_NO_V1`: только exact station/date,
   только корзины строго ниже repeated/proven running max, fresh two-sided book,
   min order, fees и source-reversal quarantine.
3. Новый receiver должен попадать в **видимый paper lifecycle**, а не только в
   observations. Старый ранний station-day slot не должен запрещать отдельную
   replacement/control lane.
4. Не складывать YES23 и NO22 как две независимые идеи: это один физический
   event и один risk group.
5. Forward acceptance: минимум20 официальных station-days/3 даты, after-cost
   PnL положителен без крупнейшей сделки, no source-reversal losses, минимум10
   fully executable cheap locks. До этого — только paper/shadow.

## Статус

`confirmed` для capture, source identity, books, repaired receiver и
исполняемости; `partial` для прибыли и winner, потому что официального
settlement ещё нет.

Live/orders/risk/Telegram не менялись.
