# Милан / LIMC — 2026-08-12, value-вход в 36°C и ложный фаворит 35°C

## Что проверяем

**Claim under test:** смогла ли новая лаборатория причинно и исполнимо купить
`YES 36°C` до финального движения рынка, а не только распознать победителя
задним числом по скриншоту.

**Вердикт: PROVEN для причинного paper-входа и исполнимых выходов; PARTIAL для
официального исхода.** `PERSISTENT_VALUE_TOP2` открыл `YES 36°C` в
`08:45:34Z` (`10:45:34 Europe/Rome`) по реальному `$1` VWAP `20¢`, когда
settlement station LIMC показывала running max `32°C`, модель давала 36°C
`27.18%`, а рынок ещё держал 35°C фаворитом по `74¢`. В `11:55:56Z` реальный
bid 36°C достиг `86¢`; к `17:45:53Z` — `99.9¢`. На скриншоте 36°C отображается
`99.9%`, но официальный WU closeout ещё не опубликован, поэтому winner и
HOLD-PnL пока не называются реализованными.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `1105165d...ab50` | 36°C отображается 99.9%, после поздней вертикальной переоценки | Screenshot / medium; точного cursor нет |
| Screenshot SHA256 `584779f0...73bd` | YES35 торговался примерно 30–75%, затем обнулился | Screenshot / medium |
| `weather_reprice_strategy_lab_v1/state.json` | frozen entry, модель, книги, fees, TP25/50/90 и текущий mark | Primary paper state / high |
| `atomic_probability_passport/latest.json` | exact LIMC/date/unit, WU operational+history max36, current book bid99.9¢ | Primary atomic evidence / high |
| `official_weather_closeouts/latest.json` | официальный closeout LIMC/2026-08-12 пока отсутствует | Official closeout surface / high |

## Хронология по времени информации

Milan local = UTC+2.

| UTC / Milan | Что было известно | Рынок | Решение |
|---|---|---|---|
| 08:32:52 / 10:32:52 | LIMC max32°C, `BEFORE_EXPECTED_WINDOW`, `HEATING_CONTINUES`; P35=32.45%, P36=27.18% | YES35 61/73¢; YES36 19/28¢ | только предыдущее наблюдение |
| 08:42:51–08:45:34 / 10:42–10:45 | max32 сохраняется, та же run-matched поверхность | YES35 64/74¢; YES36 17/20¢; `$1` полностью исполнен, 5 shares, min5 | **PERSISTENT_VALUE_TOP2 открывает YES36** |
| 09:30:55 / 11:30:55 | позиция уже положительная | bid31¢ | TP25 закрыт: `+$0.45653` after costs |
| 09:35:46 / 11:35:46 | — | bid34¢ | TP50 закрыт: `+$0.60390` |
| 11:50 / 13:50 | WU history содержит первое наблюдение 36°C | рынок быстро переносит вероятность в36 | будущий receiver физически подтверждён |
| 11:55:56 / 13:55:56 | — | bid86¢ | TP90 закрыт: `+$3.22990` |
| 12:40:10 / 14:40:10 | collector впервые сохраняет exact max36 receipt | 36 уже лидер | подтверждение не использовано задним числом для entry |
| 17:35–17:45 / 19:35–19:45 | operational и WU history max36, official final pending | скрин 36=99.9%; exact bid99.9¢ | HOLD mark `+$3.95475`; 35 обнулён |

## Почему система выбрала 36°C, хотя модель ставила выше 35°C

Это важный положительный пример ценового решения:

- 35°C имел наибольшую модельную вероятность: `32.451872%`;
- но его ask был `74¢`, то есть рынок требовал намного больше модельной оценки;
- 36°C имел вероятность `27.183738%`, но ask был только `20¢`;
- после entry fee `$0.04` ожидаемый settlement PnL `$1`-позиции оставался
  положительным: `+$0.31919`;
- 36°C был второй корзиной по вероятности и лучшей из top-2 по цене, поэтому
  `PERSISTENT_VALUE_TOP2` выбрал именно её;
- на 35°C лаборатория не создала ни одной позиции для LIMC/2026-08-12.

Следовательно, это не «угадали дешёвую корзину». Модель увидела достижимый
upper receiver, а execution-слой дождался рыночной цены ниже оценённой
вероятности.

## Что получилось по выходам

Политики — параллельные версии одной и той же paper-позиции, их нельзя
складывать как независимые сделки.

| Exit policy | Exit / mark | After-cost PnL на `$1` principal |
|---|---:|---:|
| TP25 | bid31¢ | `+$0.45653` |
| TP50 | bid34¢ | `+$0.60390` |
| TP90 | bid86¢ | `+$3.22990` |
| HOLD (current mark) | bid99.9¢ | `+$3.95475` |
| SPLIT 25/90/HOLD (current ledger) | частичные выходы + остаток | `+$2.02442` |

Для гипотетического principal `$10` вход был бы хуже из-за глубины: VWAP
`30.905¢`, total cost `$10.34547`. Поэтому ранние TP25/TP50 дали бы около
`-$0.89976` / `-$0.08791`, тогда как TP90 дал бы `+$17.28660`, а текущий hold
mark — `+$21.97737`. Это доказывает, что размер позиции и exit policy нельзя
масштабировать линейно от `$1`.

## Альтернативные объяснения

1. **Случайность модели.** Не исключена одним кейсом: официальный closeout
   pending и одна победа не доказывает прибыльность семейства.
2. **Рынок уже всё знал.** Опровергнуто для entry: 36 можно было купить по20¢,
   bid был17¢, depth `$5712.99`; финальный bid99.9¢ появился позже.
3. **Красивый график без исполнения.** Опровергнуто: frozen book содержит
   fully-filled `$1`, minimum5 shares, fees и отдельные исполнимые exit bids.
4. **35 тоже следовало купить.** Опровергнуто на времени entry: P35=32.45%
   против ask74¢; это был дорогой фаворит, не positive-value вход.

## Три преимущества

| Edge | Есть? | Доказательство | Остаточный разрыв |
|---|---|---|---|
| Weather | **yes** | exact LIMC, heating continues, P36=27.18%; позднее station max36 | official final pending |
| Timing | **yes** | entry примерно за3ч05 до первого WU 36°C observation | устойчивость на независимой серии ещё проверяется |
| Execution | **yes** | 17/20¢, min5, depth, fees; TP25/50/90 реальные bids | `$10` имеет существенное slippage |

## Повторяемость

Прямой mechanism cohort из четырёх заранее выбранных Milan/neighbor control
cases: Milan May26 (33 против ложного34), Milan Aug3 (36→35→36), Shenzhen
Aug12 (36 против ложного35) и этот Milan Aug12. Во всех `4/4` соседняя корзина
создавала сильное отвлекающее движение. Это **не base rate по всем городам**,
а условная повторяемость внутри exact-receiver/neighbor-reversal cohort.

Новый результат сильнее старых Milan cases: раньше правило было casebook или
replay; здесь новый forward lab реально открыл правильный receiver и сохранил
исполнение до исхода.

## Learning fingerprint

- `case_id`: `milan-2026-08-12-persistent-value-36c-false-35c`
- `station_icao`: `LIMC`
- `weather_regime`: pre-peak heating from32°C into upper receiver36°C
- `information_trigger`: persistent top-2 value dislocation
- `failure_layer`: no entry failure; remaining layer is exit sizing/policy
- `failure_mode`: `$1` exits work, but early TP does not scale safely to `$10`
- `opportunity_status`: actual forward paper capture; official pending
- `weather_edge`: yes
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for causal entry/books/marks; official outcome pending
- `repair_hypothesis`: do not change entry formula from this case; compare
  TP90/HOLD/SPLIT by stake-aware VWAP
- `repair_test_status`: `forward_supported_one_case`

## Следующий честный тест

1. Не менять `PERSISTENT_VALUE_TOP2`: в этом кейсе она сделала правильный выбор.
2. Считать этот вход одним economic exposure, а пять exit policies — только
   параллельным экспериментом.
3. Сравнивать TP25/50/90/HOLD отдельно для `$1` и bounded `$10` VWAP; не
   умножать долларовый PnL на десять.
4. Дождаться официального LIMC closeout и обновить HOLD/official verdict.
5. Продвигать семейство только после независимой серии: минимум20 official
   station-days/3 даты, положительный after-cost PnL без крупнейшей сделки и
   приемлемый результат при реальной глубине.

Live, orders, risk и Telegram не менялись.
