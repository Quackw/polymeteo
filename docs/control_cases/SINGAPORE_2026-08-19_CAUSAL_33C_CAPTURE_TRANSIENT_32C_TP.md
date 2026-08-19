# Singapore / WSSS — 2026-08-19, причинный захват 33°C после transient 32°C

## Что проверяем

**Главное утверждение:** Polymeteo до рыночного скачка получил причинный сигнал
продолжения прогрева от достигнутых 32°C к следующей корзине, исполнимо открыл
paper YES33 и закрыл его по сохранённой глубине с положительным PnL после fees.

**Вердикт: PROVEN** для causal paper capture, exact-minimum execution и
реализованного TP YES33. Отдельно **PROVEN** transient TP YES32. Официальный
settlement ещё не завершён, поэтому это не official-settlement прибыль.

## Простой итог

- YES33: 5 shares по 25¢, полный cost с fee `$1.296875`; один фактический TP
  receipt по bid97¢ дал **`+$3.54585` realized paper PnL**.
- YES32: более ранняя отдельная causal leg была взята по53¢; альтернативные
  TP25/TP50 дали `+$1.042125` или `+$1.60945` соответственно до обвала32.
- Нельзя складывать YES32 и YES33 как независимую прибыль station-day. Нельзя
  также складывать TP25/TP50/TP90: это альтернативные exit policies, а у YES33
  все три ссылаются на один и тот же receipt `06:15:54Z`.
- Live orders, risk, sizing и Telegram не менялись; все действия paper/shadow.

## Evidence-graded timeline

| UTC / Singapore | Что было известно тогда | Рынок / действие | Grade |
|---|---|---|---|
| 00:01 / 08:01 | WSSS day только разогревался; модельный terminal proxy почти исключал33 | YES33 bid/ask8/10¢ | Corroborated / high |
| 03:30 / 11:30 | causal current-bucket opportunity32 | 5 YES32 по53¢ | Proven / high |
| 04:30–04:35 / 12:30–12:35 | book snapshot ещё показывал operational max31; модели AIFS/IFS против33 | YES33 bid/ask3/5¢; входа33 ещё не было | Proven / high |
| 04:37:55 / 12:37:55 | causal heating observation: observed max32, `HEATING_CONTINUES`, exact next-boundary33, calibrated remaining gain median2.0°C, low0.9°C | immutable signal YES33 | Proven / high |
| 04:43:36 / 12:43:36 | тот же observation epoch; exact-minimum policy | 5 YES33 по25¢, principal `$1.25`, fee `$0.046875` | Proven / high |
| 04:45:40 / 12:45:40 | orchestration decision frozen; later book confirmed WSSS aviation max32 | YES33 bid/ask около13/25¢ | Proven / high |
| 05:40–05:50 / 13:40–13:50 | 32 ещё был transient market leader | YES32 exits по76¢/87¢ | Proven / high |
| 06:00 / 14:00 | точное WSSS observation достигло33 | рынок уже repriced к88/97¢ | Proven intraday / high |
| 06:05 / 14:05 | WU exact-station max33 впервые сохранён, observation identity WSSS / Changi Arpt | YES33 bid/ask97/98¢ | Proven intraday / high |
| 06:15:54 / 14:15:54 | executable bid depth97¢ | один exit receipt: `+$3.54585` | Proven / high |
| 09:20:55 / 17:20:55 | bid99.8¢ | hypothetical open mark `+$3.692626`, не добавляется к realized TP | Proven mark / high |
| screenshot 09:16Z / 17:16 | UI: 33°C100%; token32 ниже1% и его график упал к0 | official closeout ещё pending | Observed / high |

## Почему рынок так перевернулся

Основное объяснение — реальный переход WSSS high-water `32→33`: точное
наблюдение33 было в14:00 local и появилось в retained WU evidence в14:05.
Рынок начал переоценку раньше receipt, потому что видел продолжающийся прогрев:
YES33 вырос с ask5¢ в12:35 до24–25¢ в12:40–12:46, затем к97¢ в14:00.

Это не похоже только на графический артефакт: сохранённая two-sided книга
подтверждает bid/ask, размеры и исполнимость как входа, так и выхода. Thin-book
динамика могла усиливать ступени, но не объясняет совпадение с фактическим33.

## Почему 5¢ не является упущенной доказанной сделкой

В12:30–12:35 YES33 действительно был доступен по5¢ с большой глубиной, но на
том snapshot observed max был31, AIFS/IFS были против, а uncalibrated terminal
proxy давал P33 `0.0089%`. Положительной причинной гипотезы тогда не было.
Решение появилось в12:37:55 после нового heating observation на32; к исполнимому
exact-minimum receipt цена уже стала25¢. Поэтому честная доказанная цена —25¢,
а не hindsight5¢.

## Три преимущества

| Edge | Статус | Доказательство | Ограничение |
|---|---|---|---|
| Weather | yes | same-epoch max32, `HEATING_CONTINUES`, remaining-gain calibration20 samples /11 station-days | crossing shadow-only; official final pending |
| Timing | yes | signal за82 минуты до exact33 и примерно за76 минут до резкого repricing | не гарантирует повторяемость |
| Execution | yes | 5-share exchange minimum, ask depth, fees и exit bid VWAP сохранены | paper only |

## Opportunity accounting без задвоения

- Causal YES33: realized TP **`+$3.54585`**. TP25/50/90 — один receipt, считать
  один раз. HOLD mark `+$3.692626` — альтернативный сценарий, не плюс к TP.
- Causal YES32: TP25 `+$1.042125` или TP50 `+$1.60945`; это альтернативы.
- Weather-first YES32: только open mark `+$0.655222`; пересекается с causal32.
- Adaptive YES29: лучший альтернативный TP `+$1.023576`; пересекается с тем же
  WSSS19 economic opportunity.
- Отдельный NO33 producer позже открыл противоположную paper-side по3¢; его
  последний open mark `-$1.016832`. Это не отменяет TP YES33, но прямо
  доказывает отсутствие единого economic owner между producers.
- YES31 producers пересекаются; YES34 был открыт после шага33 и оставался
  unreached/adverse. Эти строки нельзя превращать в station-day total.

Следовательно, кейс доказывает качество отдельных входов и lifecycle receipts,
но **не доказывает суммарную прибыль портфеля WSSS19**.

## Сравнение с прежними WSSS случаями

Fingerprint: `transient current bucket / causal next-boundary / exact-minimum /
adjacent flip / realized TP / overlapping producers / official pending`.

- Aug4 и Aug12 показали source-conflict/reversal вокруг32/33.
- Aug14 поймал transient32, но не финальный33.
- Aug19 — сильный положительный counterexample: immutable replacement leg
  сохранила transient32 отдельно и до события взяла final-next33.

Нельзя автоматически объявлять Aug19 четвёртым source-conflict днём: identity
WSSS была чистой, а lag exact33 observation→collector составил около5 минут.
Повторяемый вывод уже: минимум `2/2` последних рассмотренных WSSS final
`32→33` flips (Aug14, Aug19), но только Aug19 захватил обе стадии.

## Проверка прежних ремонтов

- Exact-boundary adaptive + exact exchange minimum: **supported**.
- Immutable replacement current32→next33: **supported**.
- Causal receipt/book binding: **supported**.
- Source identity WSSS / Changi Arpt: **supported intraday**.
- Unified economic owner / conflict gate: **weakened, forward_pending** — в
  station-day остаются пересекающиеся YES29/31/32/33/34 producers.
- City Passport v2: `not_tested_for_decision`; он read-only и не должен влиять
  на bucket, gates, sizing, cohort или PnL.

## Следующий честный тест

Forward-only shadow должен на следующих WSSS днях:

1. создавать ровно одну canonical economic owner chain на station-date;
2. сохранять current-bucket TP и next-boundary replacement как разные lifecycle
   legs, но не складывать их как независимый риск;
3. требовать same-epoch heating evidence, causal book, five-share minimum и
   положительный after-cost edge;
4. не открывать дальнейший upper bucket после `target_reached`, если нет нового
   независимого weather evidence и свободного canonical owner.

Success — два новых независимых WSSS дня с правильным next-boundary capture или
корректным no-entry и без overlapping economic owners. До этого не менять live,
orders, risk, Telegram, sizing или действующую cohort.

## Артефакты

- Full chart SHA256:
  `835eb38709553d1e380db381e4e111e1cb1906d3dc223a1ac1d6733a93156625`.
- YES32 chart SHA256:
  `0187af6da172d4c138087b082d9da3a6cef9ddcfcd4fde989004d0f6ac659afc`.
- Causal entry book hash:
  `b7399d43fd8e4c032be5c279a9e59678e5041de8`.
- TP exit book hash:
  `573a9b7698f0dca859301d34fd7ca8134c77d6cf`.

## Статус

`partial`: causal paper capture и realized TP доказаны; official settlement и
повторяемость на независимых forward днях ещё pending.
