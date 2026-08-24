# Кейптаун / FACT — 2026-08-24, правильный 17→18 и риск лишнего 18→19

## Простой итог

Система сегодня **не пропустила прогрев Кейптауна**. Оперативный источник FACT
последовательно сохранил 15→16→17→18°C. Когда в 10:00 local было достигнуто
17°C, причинный стакан YES18 ещё давал исполнимый вход по 13¢: за `$1`
получалось 7.692 shares при внешнем минимуме 5. Текущий исполнимый bid YES18
позднее стал 96¢ с достаточной глубиной.

Это сильное наблюдение для Transition V2, но **не реализованная paper-прибыль**:
обе модели были shadow-only, `economic_action=NONE`, позиция и выход не
создавались. Официального settlement ещё нет.

Одновременно кейс показывает обратную сторону: после достижения 18°C FULL
оценивал переход 18→19 примерно в 64.94%, SIMPLIFIED — в 72.47%, тогда как
рынок сейчас оставляет 19°C около 3%. Если официальный итог подтвердит 18°C,
это будет отрицательная строка калибровки около городского пика, а не повод
переписывать формулу по одному дню.

## Что происходило

Cape Town local = UTC+2.

| UTC / local | Физический максимум FACT | Exact-next | Причинный рынок | Оценка FULL / SIMPLIFIED |
|---|---:|---:|---|---|
| 07:00 / 09:00 | 15°C | YES16 | ask 0.3¢ | 97.27% / 98.22% |
| 07:20 / 09:20 | 16°C | YES17 | bid/ask 2/3¢ | 95.41% / 96.64% |
| 08:00 / 10:00 | 17°C | YES18 | bid/ask 9/13¢; top ask 9.08 shares | 87.86% / 93.37% |
| 09:40 / 11:40 | 18°C | YES19 | bid/ask 49/50¢ | 64.94% / 72.47% |

Оперативные наблюдения были доставлены в atomic-контур примерно за 9–16 секунд.
Для всех четырёх переходов canary-карточки сохранили источник, reached identity,
обе вероятности, exact-next token, стакан, minimum order, цену и fee contract.

## Исполнимость YES18

В 08:09:11Z причинный стакан YES18 содержал:

- bid/ask `9/13¢`;
- 9.08 shares на верхнем ask 13¢;
- минимум заявки 5 shares;
- `$1` = 7.69230769 shares, полностью исполнимо;
- book hash `be07330a54c34f75b5c61a454e1cfd53144e34ed`;
- наблюдаемый entry fee `$0.0435`, total cost `$1.0435`.

В 09:42:40Z, уже при reached18, bid YES18 был только 15¢. Поэтому ранний TP
по одному этому промежуточному стакану был бы небольшим. На момент проверки
текущий CLOB показывал bid 96¢ с 23.08 shares — гипотетические 7.692 shares
можно было бы продать полностью. Но это только **bounded open mark / shadow
counterfactual**, не actual fill и не realised TP.

## Обнаруженная несогласованность отчётных слоёв и результат ремонта

Canary observer пометил переходы 17→18 и 18→19 как `ALL_STAGES_PROVEN` и
сохранил exact same-generation books. Однако edge projection для тех же
переходов оставил `CAUSAL_BOOK_SNAPSHOT_TOO_LATE`: decision timestamp записан
с точностью до секунды, а получение уже причинно захваченного стакана — с
микросекундами чуть после этой целой секунды.

Это не потеря рынка и не ошибка прогрева. Это была узкая несогласованность
часов между двумя read-only projections. Она исправлена отдельной границей
`TRANSITION_CAUSAL_CLOCK_FEATURE_DIAGNOSTICS_V1_20260824T124649Z`: downstream
использует максимум только уже сохранённых atomic clocks и не ищет новый,
ближайший или поздний стакан.

Сам Кейптаун произошёл до этой границы и не переписывается задним числом.
Forward-проверка после границы закрыта на независимых KMIA и LFPB: оба случая
получили exact same-generation book и исполнимый edge быстрее пяти минут.

## Доказательства и границы

- Screenshot SHA256: `727efe6620b9e89abc99ee96c4443f5ec3ea4bf90aed80f4b15d2fbb8d4102e9`.
- Atomic requests/captures FACT 2026-08-24: reached15, 16, 17, 18 — PROVEN.
- Transition V2 Canary 1 cards: четыре `CANARY1_ALL_STAGES_PROVEN`,
  `economic_action=NONE`.
- Current CLOB YES18: bid up to 96¢; это текущая исполнимая котировка, не
  официальный результат.
- Official closeout: `NO_EVIDENCE`, `station_day_registered_closeout_not_due`.
- В проверенных canonical paper portfolio/accounting/orchestrator surfaces
  позиции FACT/2026-08-24 не найдено; видимы только shadow canary cards.

## Dale Proof

- **PROVEN:** FACT достиг 15→16→17→18; при reached17 YES18 был исполним по
  13¢; обе модели дали высокий P(next); exact token/book/depth/minimum сохранены.
- **PROVEN:** текущий bid YES18 96¢ имел достаточную глубину для исходных
  7.692 shares.
- **PARTIAL:** timing/денежный edge Кейптауна — вход и поздний bid доказаны, но paper
  position и realised exit отсутствуют.
- **NO_EVIDENCE:** официальный settlement и official hold PnL.
- **CONTRADICTED:** утверждение, что downstream вообще не получил causal book.
  Canary получил его; конфликт находится в отдельной edge projection clock.

## Learning fingerprint

- `case_id`: `cape-town-2026-08-24-reached17-yes18-peak-calibration`
- `station_icao`: `FACT`
- `weather_regime`: rapid morning step heating to 18°C
- `information_trigger`: fast FACT reached17 with same-generation YES18 book
- `failure_layer`: read-only edge projection timestamp reconciliation
- `failure_mode`: causal book exists but second projection marks it too late
- `opportunity_status`: executable shadow observation; no economic action
- `weather_edge`: yes
- `timing_edge`: yes, bounded
- `execution_edge`: yes for entry and current mark; no realised exit
- `evidence_grade`: confirmed except official close and realised PnL
- `repair_hypothesis`: carry atomic event time/book ID unchanged into edge;
  no fallback and no model/filter change
- `repair_test_status`: edge-clock repair installed; forward causal chain 2/2
  PROVEN on independent KMIA/LFPB; Cape Town remains pre-boundary diagnostic

## Следующий честный тест

1. Дождаться официального FACT closeout и разметить отдельно 17→18 и 18→19.
2. Не менять вероятности по одному кейсу; добавить его в near-peak calibration.
3. Timestamp precision между canary observer и edge projection уже закрыта
   отдельным repair и forward `2/2`.
4. До отдельной paper activation boundary не создавать позицию.

Live trading, orders, risk и Telegram не менялись.
