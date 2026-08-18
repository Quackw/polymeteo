# Сеул / Инчхон — 2026-08-18: 31°C после ротации 29/30 и поздний paper YES32

## Что проверяем

**Утверждение:** Polymeteo имела причинно обоснованный и исполнимый вход в
отображаемого победителя YES31 до его поздней переоценки.

**Вердикт: UNPROVEN.** Скрины подтверждают поздний рост 31°C к 99.9%, а
станционные данные подтверждают максимум RKSI 31°C в 05:30Z. Но сохранённого
раннего стакана YES31, связывающего погодный сигнал с доступной ценой, в этом
разборе нет. Поэтому график доказывает движение, но не реальный вход снизу.

При этом другой вывод доказан сильнее: система открыла paper YES32 по
1.0127¢ в 06:42Z, уже после максимума31 и двух последовательных наблюдений
30°C. Это повторяющийся phase/upper-bias промах, а не minimum-order блокировка.

Статус: `partial / displayed winner31 / official pending / wrong32 entry proven`.

## Доказательства

| Источник | Что видно | Класс / уверенность |
|---|---|---|
| Три пользовательских скрина, capture mtime 10:38:30–10:39:17Z | 31°C отображается 99.9%; 29°C ранее росла примерно к45–48%, 30°C дважды подходила к70%+, затем обе обнулились | Observed / high для графика; не fill и не settlement |
| Server68 atomic passport RKSI18 | WU progression: 29 в03:00, 30 в04:00, 31 в05:30, затем 30 в06:00/06:30/07:00/07:30, 29 в08:00 | Corroborated / high |
| Server68 adaptive receiver state | PAPER_ENTRY YES32: ask/VWAP 1.012658¢, 98.75 shares, total cost $1.04949367, entry06:42:34Z, clean WU authority max31 | Corroborated / high |
| Тот же state, mark07:50:44Z | executable bid0.1¢, open mark −$0.95567623; TP lanes ожидали `target reached` | Corroborated / high |
| Cycle6 rotation bottom shadow | В04:01:15Z при authorized max29 наблюдал YES32 как offset+3: previous ask1.2¢, current bid2.9¢, но position_created=false | Corroborated / high |
| Official closeout passport | `NO_EVIDENCE`, source not finalized, reason `station_day_registered_closeout_not_due` | Corroborated / high |

Неизвестно: точный часовой пояс графика Polymarket, cursor timestamps для
видимых пиков29/30/31, ранний bid/ask/depth YES31 и официальный финальный
settlement. Видимые 99.9% не подменяют official result.

## Что происходило

Станция `RKSI`, `Asia/Seoul` (UTC+9), market unit C, nearest-integer buckets.

| UTC / Сеул | Что было известно | Рынок / действие |
|---|---|---|
| 03:00 / 12:00 | WU достигла29°C | На полном графике 29 позднее виден существенный, но проигравший подъём; causal book этого окна pending |
| 04:00 / 13:00 | WU достигла30°C | 30°C становится серьёзным конкурентом; в04:01 rotation observer следит за YES32 offset+3, но не создаёт позицию |
| 05:30 / 14:30 | WU впервые достигла31°C | Это физическое достижение отображаемого лидера; timestamped YES31 book отсутствует |
| 06:00 и06:30 / 15:00 и15:30 | Два последовательных print30°C после high31 | Причинный ряд уже показывает охлаждение/плато ниже high |
| 06:40:45–06:42:34 / 15:40–15:42 | Authority max31 GREEN, но source observation классифицирован как `HEATING_CONTINUES` | Adaptive paper покупает YES32 по1.0127¢, $1.04949 total |
| 07:50:44 / 16:50 | YES32 bid0.1¢ | Исполнимый mark позиции −$0.95568; TP не сработал |
| 08:00–09:30 / 17:00–18:30 | 29→28→29→28°C | Нагрев закончился, новый максимум не появился |
| 10:38–10:39 / 19:38–19:39 | Пользовательские скрины | 31°C 99.9%; 29/30 и остальные показанные ветки около нуля |

## Альтернативные объяснения

1. **Phase classifier не учёл post-high cooling.** Наиболее сильное: YES32
   открыт после последовательности31→30→30, но receipt всё ещё говорит
   `HEATING_CONTINUES`.
2. **Модель считала короткое охлаждение временным и ожидала reheating.** Это
   возможно как прогнозная гипотеза, но weather_probability32=44.69% выглядит
   плохо согласованной с фактическим поздним временем и морским режимом;
   требуется разложение признаков receipt-time.
3. **Рынок 31 переоценился на settlement/news, а не на ранний station print.**
   Скрин без cursor time не различает причины финального скачка.
4. **Тонкий стакан/одна сделка создали пики29/30.** Возможно для отдельных
   зубцов, но длительные линии и итоговая ротация делают чисто UI-артефакт менее
   вероятным. Исполнение этих пиков всё равно не доказано.

## Три преимущества

| Edge | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | no для фактического YES32; unknown для раннего YES31 | high31 уже достигнут, затем30/30; P32=44.69% | post-high cooling не отменил `HEATING_CONTINUES` |
| Timing | partial | WU31 известна в05:30Z задолго до скрина | нет causal YES31 book, поэтому lead над рынком не измерен |
| Execution | yes для проигравшего32; unknown для победителя31 | фактический fill32 и bid mark сохранены | ранний31 bid/ask/depth отсутствует |

## Что взяли и упустили

- YES32: `captured and executable paper`, но процесс выбора корзины был
  неблагоприятным; open mark −$0.95567623, official HOLD pending.
- YES31: `directionally visible; execution unproven`. Нельзя считать
  пропущенную прибыль по графику без причинного стакана.
- 29°C и30°C: крупные теоретические внутридневные движения видны, но exact
  entry/exit bid, depth и causal timing отсутствуют; realized TP не заявляется.
- Все ветки RKSI18 — один station-day risk. Их нельзя складывать со старыми
  Cycle6/rotation/adaptive линиями как независимую прибыль.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `seoul-2026-08-18-31c-winner-late-cooling-32c-entry`
- `station_icao`: `RKSI`
- `weather_regime`: coastal midday high then sustained cooling
- `information_trigger`: WU settlement-station 31°C print
- `failure_layer`: weather reasoning / phase / basket selection
- `failure_mode`: `HEATING_CONTINUES` survived two lower post-high prints and selected +1 upper bucket
- `opportunity_status`: wrong32 captured; displayed31 execution unproven
- `weather_edge`: no for actual entry
- `timing_edge`: partial
- `execution_edge`: yes for wrong32, unknown for31
- `evidence_grade`: partial
- `repair_hypothesis`: `POST_HIGH_COOLING_PHASE_INVALIDATION_V1`
- `repair_test_status`: `forward_pending`

Ближайшие случаи:

1. `SEOUL_2026-08-11_SOURCE_LAG_UPPER_BIAS_33C`: поздний upper YES33 вместо
   отображаемого32 при coastal peak и source timing problem.
2. `seoul-2026-08-14-30c-winner-after-30-31-flips`: позиции YES32/33 при
   отображаемом winner30.
3. `MANILA_2026-08-18_TRANSIENT_28C_AND_MISSED_29C_WRONG_30C_LOCK`: соседняя
   верхняя корзина30 вместо отображаемого29.

В узком cohort `Seoul screenshots with proven upper paper entry and displayed
lower winner` механизм повторился **3/3 reviewed station-days**: Aug11,
Aug14, Aug18. Это поддерживает проблему, но не доказывает универсальный gate.

## Проверка прежнего исправления

- Adaptive minimum sizing сработал: minimum order не блокировал позицию.
- Settlement station, date, unit, authority и token identity были чистыми.
- Fast Causal Heating clean boundary (`08:34:34Z`) наступила после входа
  `06:42Z`, поэтому новый speed/heating ремонт этим случаем **не тестируется**.
- HKO replacement repair относится только к HKO и не должен расширяться на
  RKSI без отдельной forward-когорты.
- Текущий кейс ослабляет старый phase classifier, но не settlement safeguards.

## Следующий честный тест

Отдельный shadow-аудит `POST_HIGH_COOLING_PHASE_INVALIDATION_V1`, без изменения
действующих когорт:

1. После нового daily high хранить последовательность свежих settlement prints.
2. Если два последовательных print ниже high и slope неположительный, помечать
   будущий `HEATING_CONTINUES` как phase-conflict observation.
3. Сравнить текущий selector и conflict-shadow на минимум 20 независимых
   coastal station-days: exact-bucket hit, official HOLD PnL, TP25/50/90,
   skipped true reheats и PnL без крупнейшего winner.
4. Успех: меньше upper losses и положительный результат без top1, без пропуска
   доказанных reheating cases. Провал: gate режет реальные вторые максимумы или
   улучшение держится на одном кейсе.

Settlement, identity и execution guards не ослаблять. Live/orders/risk/Telegram
не включать.

## Статус

`partial / displayed31 / official pending / wrong32 paper entry proven / recurring upper-phase error`.
