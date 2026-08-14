# Шэньчжэнь / ZGSZ — 2026-08-11, Lau Fau Shan 36→37°C

## Что проверяем

**Утверждение:** до вертикального роста `YES 37°C` у Polymeteo был причинный
погодный сигнал, исполнимая книга и заранее заданная paper-стратегия, которая
могла купить будущую победную корзину без знания результата.

**Вердикт: PROVEN для причинного paper-входа и последующей рыночной
переоценки; PARTIAL для всей сделки до official settlement.** Новый
`HEATING_MOMENTUM` увидел достигнутый максимум `36°C`, фазу
`EXPECTED_PEAK_WINDOW` и вердикт `HEATING_CONTINUES`, после чего купил
следующую корзину `YES 37°C` по средней цене `14¢`. Через пять минут ветка
`REPRICE_TP25` закрылась по средней bid `19.7¢` с результатом `+$0.30764` на
$1 после всех затрат. Зеркальная `HOLD_OFFICIAL` позднее имела исполнимый mark
`+$6.09235` при bid `99.9¢`.

Официальный источник ещё не финализирован. Цена `99.9%` на скрине и mark HOLD
не являются официальным выигрышем. Статус: `captured by experimental paper
lab / official outcome pending`. Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-29b357a2-04ad-4d5c-93bf-a8851b950141.png` | `37°C` около `99.9%`; до позднего скачка линия долго стояла примерно в районе 10–15% | Observed / high; не settlement |
| Скрин `codex-clipboard-7b3b5172-a84f-4388-98d0-2fe8899f4468.png` | `36°C` долго торговался примерно 30–50%, поздно достигал около 78% и затем обнулился | Observed / high; точный cursor time неизвестен |
| Server68 jump-forward journal | Jump `35→36°C` и same-generation книги 36/37/38 | Corroborated / high |
| `weather_reprice_strategy_lab_v1` state/actions | Точный entry 37, fee, shares, TP25 close и HOLD mark | Corroborated / high |
| v12 atomic/source artifact | Exact settlement identity `45035 / Lau Fau Shan`, наблюдение 37°C и receipt clock | Corroborated / high |
| Official closeout passport | `source_finalized=false`, причина `station_day_registered_closeout_not_due` | Corroborated / high |

Скриншоты сделаны `2026-08-11T13:23:49Z` и `13:24:05Z`
(`21:23–21:24` в Шэньчжэне). Это время снимка, а не входа. Часовой пояс оси
Polymarket неизвестен и не используется как доказательство.

## Контракт источника

- Market key: `ZGSZ`, date `2026-08-11`, unit `C`, rule `nearest_integer`.
- Settlement observation: только HKO id `45035`, name `Lau Fau Shan`.
- Физическая аэропортовая станция ZGSZ не подменяет settlement identity.
- WU exact-history запись 37°C: local `14:00 HKT`, UTC `06:00`.
- Первый доказанный receipt этой 37°C записи: `07:50:05Z`.

Таким образом, подтверждающий API принёс 37°C примерно через 110 минут после
времени наблюдения. Вход 06:15 не мог использовать этот будущий receipt и не
использовал его: он опирался на ранее известные 36°C и продолжающийся прогрев.

## Причинная временная цепочка

| UTC / Shenzhen | Что было известно | Книга | Решение |
|---|---|---|---|
| 05:10:31 / 13:10 | Lau Fau Shan max переходит 34→35°C | 37 ask около 2–3.57¢ avg | Jump cohort сохраняет дешёвую `current+2` paper-возможность |
| **05:50:28 / 13:50** | Exact open-day high-water переходит **35→36°C**; phase `EXPECTED_PEAK_WINDOW`, `HEATING_CONTINUES` | — | Причинный сигнал на следующую ступень создан |
| **05:58:03 / 13:58** | Тот же max36 связан с atomic generation | **YES37 bid 10¢ / ask 14¢ / avg $1 14.285714¢**, 7 shares, min5 | Jump-forward cohort фиксирует `PAPER_ENTRY` для `current+1` |
| 06:00 / 14:00 | Lau Fau Shan фактически наблюдает 37°C | Публикационный receipt ещё отсутствует | Этот факт ещё нельзя использовать в решении |
| **06:15:54 / 14:15** | max36, heating signal ещё актуален; run-matched P(37)=43.653575% | **bid 11¢ / ask 14¢ / avg $1 14¢**, spread3¢ | Reprice lab открывает HOLD и TP25: 7.142857 shares, fee $0.043, total cost $1.043 |
| **06:21:16 / 14:21** | Новый exact receipt37 всё ещё не доступен | avg exit bid `19.7¢` | TP25 закрывается: gross $1.40714, exit fee $0.0565, **PnL +$0.30764** |
| 06:50:52 / 14:50 | Operational chain всё ещё удерживает max36 | 36 avg ask15.238¢ | Отдельный `PEAK_TRANSITION` ошибочно открывает YES36; это независимый исследовательский вход |
| **07:50:05 / 15:50** | WU exact collector впервые получает запись 37°C, наблюдавшуюся в 06:00Z | Рынок уже существенно переоценён | Подтверждение приходит слишком поздно для дешёвого post-proof entry |
| 14:01:06 / 22:01 | Exact high-water37 сохранён, но latest intraday freshness уже `NO_EVIDENCE` | YES37 bid `99.9¢` | HOLD executable mark `+$6.09235`; это не realized settlement |
| 14:06:59 / 22:06 | Closeout ещё не due/final | — | Official status остаётся `NO_EVIDENCE` |

## Что именно удалось взять

### Правильный `YES 37°C`

- signal family: `HEATING_MOMENTUM`;
- weather probability: `0.43653575`;
- entry best bid/ask: `0.11 / 0.14`;
- average $1 ask: `0.14`;
- shares: `7.14285714`, что выше `order_min_size=5`;
- entry fee: `$0.043`, total cost `$1.043`;
- expected official PnL на входе: `+$2.07511`;
- TP25 realized paper PnL: `+$0.30764`;
- HOLD current proven executable mark: `+$6.09235`.

Jump-forward observer независимо зафиксировал почти тот же вход на 17 минут
раньше по avg `14.285714¢`. Это **не вторая складываемая прибыль**: два
исследовательских контура наблюдали один и тот же token и один механизм.

### Ошибочный поздний `YES 36°C`

После правильного входа другая семья `PEAK_TRANSITION` открыла 36°C по avg
`15.238095¢`. Последний proven bid был `0.1¢`, mark `-$1.03615`. Это показывает,
что лаборатория умеет одновременно захватить правильный upper transition и
создать неправильный lower-bucket вход. Результаты signal families нельзя
складывать или выбирать задним числом.

Причина ошибки понятна: в 06:50 chain ещё не получила exact 37°C receipt и
видела max36. Рынок оказался быстрее WU exact API. После receipt37 lower exact
bucket36 должен немедленно маркироваться `weather_invalidated`, даже если bid
исчез или lifecycle уже держит старую цену.

## Почему график выглядит «хер пойми что»

Это не случайный набор линий, а гонка соседних градусов:

1. До максимума36 рынок распределял вероятность между 36 и37.
2. При max36 корзина36 выглядела текущим фаворитом, а37 — следующей ступенью.
3. Продолжающийся нагрев дал системе основание купить37 заранее, пока рынок
   ещё просил 14¢.
4. Когда Lau Fau Shan фактически напечатала37, exact36 физически перестал быть
   победителем; 36 рухнул, 37 вырос к100%.

Скрин скрывает главный полезный факт: цена37 была не просто низкой — перед
входом уже существовали max36, pre-peak timing и `HEATING_CONTINUES`.

## Альтернативные объяснения

1. **Это случайный market spike.** Против: 37 был взят по полной $1 ask-книге,
   затем имел исполнимый bid20¢ и позднее bid99.9¢; exact Lau Fau Shan также
   сохранила max37.
2. **Система узнала 37°C раньше рынка.** Нет: exact receipt37 пришёл только
   07:50Z. Преимущество было прогнозно-физическим — max36 + continued heating.
3. **Цена 99.9% уже равна официальной победе.** Нет: closeout ещё pending.
4. **Нужно всегда держать до 99.9%.** Нет: это известно только задним числом.
   TP25 и HOLD были заранее зафиксированными независимыми политиками.
5. **Можно просто умножить $1 результат на $10.** Нет: latest state даёт для
   `$10` exit `NO_EVIDENCE`; глубина и slippage не доказаны.

## Три преимущества

| Преимущество | Статус | Доказательство | Остаточный риск |
|---|---|---|---|
| Weather edge | yes, forecast/physics | exact max36 + `HEATING_CONTINUES`, run-matched P37=43.65% | 37 ещё не была receipt-confirmed на входе |
| Timing edge | yes | entry06:15 до exact receipt07:50 и до vertical reprice | окно зависело от устойчивости прогрева |
| Execution edge | yes for $1 | avg14¢, 7.14 shares≥5, bid/ask/spread/fee сохранены | $10 liquidation `NO_EVIDENCE` |

## Ограниченные контрфакты

- Фактический TP25: `+$0.30764` на $1 после entry+exit fee.
- Фактический HOLD mark: `+$6.09235`; это ещё не realized official PnL.
- Ошибочный 36 mark: `-$1.03615`.
- Выбрать HOLD только потому, что он теперь лучше TP25, нельзя. Честный вывод
  появится только после prospective сравнения TP25/TP50/TP90/split/HOLD.

## Связь с прошлыми случаями

Ближайший прямой контроль —
`SHENZHEN_2026-08-04_31C_TRANSITION_AND_32C_COLLAPSE`: тогда нижняя ступень31
победила, а32 сначала торговалась высоко и рухнула. Текущий кейс — зеркальный:
upper37 действительно была достигнута, а прежний фаворит36 обнулился.

В узком reviewed Shenzhen adjacent-degree cohort сейчас `2 matching / 2
comparable` скрина: один failed upper (Aug4), один successful upper (Aug11).
Это прямо запрещает правило «в Шэньчжэне всегда брать следующую ступень».
Нужна причинная развилка по heating/cooling, а не городовой blacklist.

Learning fingerprint:

- `case_id`: `shenzhen-2026-08-11-lau-fau-shan-37c-heating-momentum`
- `weather_regime`: exact max36 / continued heating / adjacent upper transition
- `information_trigger`: Lau Fau Shan high-water35→36 plus pre-peak heating
- `failure_layer`: exact-source receipt latency + lower-bucket invalidation
- `failure_mode`: correct upper captured, but later lower peak-transition also opened
- `opportunity_status`: captured by two overlapping paper observers
- `weather_edge`: yes, causal forecast/physics
- `timing_edge`: yes
- `execution_edge`: yes for $1
- `evidence_grade`: paper entry and reprice proven / official outcome pending
- `repair_hypothesis`: low-latency HKO shadow receipt plus hard lower-bucket invalidation
- `repair_test_status`: supported_by_one_forward_case

## Следующий честный тест

Не менять monetary formula по одному победителю. Добавить bounded paper/shadow
проверку `ZGSZ_HKO_LOW_LATENCY_AND_INVALIDATION_V1`:

1. Параллельно WU читать официальный HKO real-time temperature для exact name
   `Lau Fau Shan`; строить монотонный station-day max только из receipt-timed
   наблюдений exact local date.
2. Первые 20 station-days использовать HKO только как shadow clock, не как
   разрешение денег; сравнить время первого max с WU exact receipt и official
   final.
3. При новом доказанном max `T+1` немедленно invalidировать все exact `T`
   positions и отделять старый mark как `last_pre_invalidation_mark`.
4. Сводить дубли jump-forward/reprice по station/date/token, не складывать их
   как независимый капитал или прибыль.
5. Продолжать prospective TP25/TP50/TP90/split/HOLD на одном entry group и
   оценивать total PnL, capital, missing marks и результат без крупнейшей сделки.
6. Не ослаблять exact identity `45035/Lau Fau Shan`, date/unit, min-order,
   fill, depth, fee и official-final gates.

HKO публикует timely machine-readable open data и отдельно показывает Lau Fau
Shan в regional observations, но данные provisional. Поэтому это кандидат на
более быстрый shadow source, а не готовая замена settlement contract.

## Статус

`paper capture PROVEN / official outcome pending / source-latency repair`
`forward test proposed`.
