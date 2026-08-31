# Settlement Source Parity v1 — доказательный отчёт

## Простой итог

Создан отдельный read-only аудит, который сравнивает полный оперативный ряд
точной settlement-станции с её поздним официальным closeout. Он не меняет
settlement identity, не снимает защитные gates автоматически и не влияет на
сделки.

Для уже сопоставимых архивных дней результат: `53/53 PROVEN_MATCH`,
`0 mismatch`:

| Станция | Сопоставимых дней | Совпало | Расхождений |
|---|---:|---:|---:|
| EDDM | 13 | 13 | 0 |
| EFHK | 13 | 13 | 0 |
| EPWA | 13 | 13 | 0 |
| ZSPD | 14 | 14 | 0 |

Ещё 24 старых station-day имеют официальный closeout, но не имеют сохранённой
оперативной серии. Они отмечены `NO_OPERATIONAL_EVIDENCE` и не используются как
доказательство parity.

## Контроль 22 августа

| Станция | Оперативный максимум | Наблюдений | Финальный максимум | Статус |
|---|---:|---:|---:|---|
| EDDM | 21°C | 39 | — | `WAITING_FINALIZED` |
| EFHK | 18°C | 41 | — | `WAITING_FINALIZED` |
| EPWA | 23°C | 41 | — | `WAITING_FINALIZED` |
| ZSPD | 31°C | 52 | 31°C | `PROVEN_MATCH` |

ZSPD finalized value впервые сохранён в `2026-08-22T16:08:41Z`. Европейские
station-day на момент снимка ещё не закончились локально, поэтому отсутствие
finalized value является ожидаемым ожиданием, а не ошибкой.

## Строгая связь

Каждая строка требует:

- exact `station + local_date`;
- доказанный и полностью сохранённый оперативный ряд;
- одинаковую native/market unit;
- finalized closeout с `settlement_source_identity_status=PROVEN`;
- отдельные hashes оперативного payload, official passport и parity row.

Nearby station/date, другая единица и неполный ряд не принимаются. D+1/D+2
значения не угадываются и не восстанавливаются из будущего.

## Dale Proof

### PROVEN

- Исторические comparable rows: `53/53 match`, `0 mismatch`.
- 22 августа: ZSPD `31°C → 31°C`, `1/4 PROVEN_MATCH`.
- Targeted identity/intraday/closeout/parity suite: `135 passed`.
- Final full suite: `6044 passed, 29 skipped, 180 subtests`.
- `automatic_gate_changes=0`, `decision_influence=false`.

### PARTIAL

- EDDM, EFHK и EPWA за 22 августа имеют полные оперативные maxima, но их
  текущие final values ещё не опубликованы после местного rollover.

### NO_EVIDENCE

- 24 более старых дня не имеют сохранённой оперативной серии и не включаются в
  знаменатель parity.

### CONTRADICTED

- Нет подтверждённых расхождений среди 53 сопоставимых дней.

## Safety

- Local read-only audit; Server68 deployment/restart/boundary: `0`.
- Formula, FULL/SIMPLIFIED, bucket, threshold, sizing, owner, TP, positions,
  cohort и PnL не менялись.
- Live trading, real orders, risk и Telegram остаются выключенными.

## Следующий gate

После местной полуночи повторно прочитать уже существующий official closeout
board. Если EDDM, EFHK и EPWA дадут exact finalized values, собрать итог
`4/4`. Если D+1 не опубликует значение, сохранить ожидание до D+2; после D+2
оставить явный evidence gap, а не снимать gate.
