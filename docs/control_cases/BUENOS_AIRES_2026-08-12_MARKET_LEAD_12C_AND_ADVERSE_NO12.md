# Буэнос-Айрес / SAEZ — 2026-08-12: рынок опередил источник, YES12 пропущен, NO12 взят против 92%

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо купил `YES 12°C` до
поздней переоценки рынка.

**Вердикт: CONTRADICTED.** Позиции `YES 12°C` не было. Лаборатория открыла
восемь других уникальных paper entry groups (`YES 10/11/13/14/15`), а в
`18:10:37Z` купила противоположный `NO 12°C` по средней ask `8¢`. В том же
атомарном снимке рынок уже давал `YES 12°C` bid/ask `92/96¢`, тогда как
модель всё ещё оценивала `NO 12°C` в `67.15%`. Через несколько минут
операционный SAEZ-источник поднял max с 11°C до 12°C, и executable bid
`NO 12°C` упал до 1–2¢.

Это причинный и исполнимый paper-вход, но не доказанный официальный убыток:
settlement-aligned WU history на момент разбора ещё показывала 11°C,
официальный closeout отсутствовал.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Screenshot SHA256 `e059ce6f...057d` | 12°C отображается 92%, 13°C 9%; поздний вертикальный перенос в 12°C | Observed / high для изображения, без cursor book |
| Atomic generation `e45f0ffb...028c` | entry book 18:10:37Z: YES12 `92/96¢`, NO12 `4/8¢`; $1 NO fill 12.5 shares | Corroborated / high |
| Reprice lab state | NO12 entry, fee, probability, 5 exit lanes одного entry group; YES12 позиции нет | Corroborated / high |
| Trigger evaluation `b0982a...` | сигнал создан при max11, AFTER_EXPECTED_WINDOW, P12=32.85%, P(NO12)=67.15% | Corroborated / high |
| Latest atomic source | operational max12, observation 18:00Z; settlement history max11; source conflict | Corroborated / high |
| Official closeout | SAEZ 2026-08-12 ещё не закрыт | NO_EVIDENCE для финального outcome |

## Хронология по информации, доступной тогда

SAEZ работает в `America/Argentina/Buenos_Aires` (UTC−3), native unit °C,
nearest-integer buckets.

| UTC / local | Известная погода | Рынок и модель | Действие |
|---|---|---|---|
| 14:25:44 / 11:25:44 | max11, expected peak window, HEATING_LIMITED | P11=12.88%; YES11 avg9.09¢ | `PRICE_RECHECK_REACHED` покупает YES11 |
| 16:35:34 / 13:35:34 | max11, HEATING_LIMITED | P12=32.85%, P13=32.01%; YES13 avg13¢ | `PERSISTENT_VALUE_TOP2` покупает YES13 |
| 17:40:53 / 14:40:53 | source max11, AFTER_EXPECTED_WINDOW | P12=32.85%, следовательно P(NO12)=67.15% | создаётся `ADJACENT_EXCLUSION NO12` |
| **18:10:37 / 15:10:37** | атомарный source всё ещё max11, observed17:56:49Z | **рынок уже YES12 92/96¢; NO12 4/8¢** | **NO12 исполнимо куплен по8¢, fee4.6¢** |
| 18:16:49 / 15:16:49 | operational fast source впервые в retained chain показывает12 | рынок удерживает12 лидером | NO12 bid падает к1–2¢ |
| 18:26:56 / 15:26:56 | operational max12; WU settlement history пока max11 | screenshot12=92%,13=9% | official outcome pending |

## Что реально заработало и потеряло

Policy lanes не являются отдельными экспозициями: каждые пять строк одного
`entry_group_id` сравнивают выходы на одной покупке.

| Entry group | Результат на момент разбора |
|---|---:|
| MODEL_REVISION YES11 avg15.24¢ | TP25 `+$0.281305`; другие lanes позже около `−$0.16314` |
| PRICE_RECHECK_REACHED YES11 avg9.09¢ | TP25 `+$0.42886`; TP50/TP90 `+$1.14630`; HOLD mark `+$0.41918` |
| PERSISTENT_VALUE_TOP2 YES13 avg13¢ | mark около `−$0.89719` |
| ADJACENT_EXCLUSION NO12 avg8¢ | latest proven mark около `−$0.80825`; official pending |

Следовательно, система поймала несколько торговых переоценок YES11, но не
выбрала показанный лидирующий exact bucket12. Текущий negative mark NO12 нельзя
называть официальным убытком до settlement.

## Почему это произошло

Первичная причина — **не плохой стакан**. Стакан был сохранён и $1 полностью
исполним. Причина — экстремальное расхождение probability layer и рынка:

- модель: P(12)=32.85%, P(NO12)=67.15%;
- рынок на входе: YES12 92/96¢, NO12 4/8¢;
- точный источник был на 11°C и отставал от нового 12°C print примерно на
  несколько минут;
- `ADJACENT_EXCLUSION` интерпретировал дешёвый NO как огромный value и не
  потребовал независимого подтверждения, почему рынок уже почти locked на12.

Это не доказывает, что рынок всегда прав. Но при расхождении примерно 59
процентных пунктов, source age около14 минут и близком окончании дневного окна
нужна отдельная проверка `market-leading-source`, а не автоматическая ставка
против консенсуса.

## Альтернативные объяснения

1. **Рынок получил новый SAEZ print раньше нашего operational snapshot.**
   Наиболее вероятно: YES12 уже92% в 18:10Z, retained source показал12 лишь
   после18:16Z.
2. **Рынок просто предсказывал следующий градус, не имея нового print.**
   Возможно: screenshot не раскрывает участников и внешний источник.
3. **NO12 мог всё ещё выиграть при позднем 13°C.** Возможно; поэтому official
   loss не заявляется. Но входной mark и последующий 12°C print adverse.
4. **Подмена станции/единицы.** Не поддерживается: market station и settlement
   station обе SAEZ, native C, local date aligned.

## Три преимущества

| Edge | Статус | Почему |
|---|---|---|
| Weather | **no для winner12** | модель сильно недооценила12 и переоценила13/NO12 |
| Timing | **no для winner12** | market move опередил retained source; YES12 не был выбран |
| Execution | **yes для фактического NO12; unknown для раннего дешёвого YES12** | NO12 book/fill/fee доказаны; ранний YES12 book до lock не сохранён как entry |

Классификация: `YES12` — **missed by logic/timing, early execution unproven**;
`NO12` — **captured and executable, adverse mark, official pending**;
`YES11` — **captured profitable reprice**, но не доказанный settlement winner.

## Сравнение с прежними кейсами

- Нью-Йорк 11 августа: ранний exact winner был взят, но поздний hotter bucket
  куплен из-за unconditional overshoot probability.
- Циндао 12 августа: max32 был известен, но raw EV предпочёл дешёвый33.
- Чикаго 11 августа: центральный winner80 не взят, выбирались дешёвые upper.
- Кейптаун 12 августа: repaired receiver нашёл exact23, но monetary lane его
  не открыл.

В этом вручную определённом механистическом наборе `4/4` кейса показывают
недостаточную защиту central/reached bucket от дешёвых соседних ставок. Это
не оценка общей частоты: denominator выбран по сходству механизма.

## Learning fingerprint

- `case_id`: `buenos-aires-2026-08-12-market-lead-12c-adverse-no12`
- `station_icao`: `SAEZ`
- `weather_regime`: cool winter day / late one-degree transition / after-window
- `information_trigger`: extreme model-market divergence before retained 12°C print
- `failure_layer`: source timing plus central-bucket calibration
- `failure_mode`: ADJACENT_EXCLUSION bought NO12 against a 92% YES market without market-leading-source confirmation
- `opportunity_status`: winner YES12 missed; opposite NO12 captured
- `weather_edge`: no
- `timing_edge`: no
- `execution_edge`: yes for actual NO12
- `evidence_grade`: corroborated for entry and mark; official outcome pending
- `repair_hypothesis`: quarantine extreme disagreement until fresh exact-station refresh or independent same-station confirmation; separately score market-leading-source events
- `repair_test_status`: `forward_paper_required`

## Следующий честный тест

1. Не менять текущий frozen formula по одному незакрытому outcome.
2. Создать shadow-only `MARKET_LEADS_SOURCE` cohort: при `|market_p-model_p|`
   выше50pp и source age выше5m немедленно запрашивать exact station +
   settlement history и повторно строить atomic book.
3. Пока refresh не завершён, не открывать ставку **против** >90% рынка;
   записывать её observation-only с точной причиной.
4. Отдельно оценивать central/reached bucket и overshoot next bucket; не
   заменять central receiver дешёвым adjacent автоматически.
5. Сравнить минимум20 независимых station-days: official HOLD, TP25/50/90,
   after-cost mark и результат без крупнейшей сделки.

Live/orders/risk/Telegram не менялись.
