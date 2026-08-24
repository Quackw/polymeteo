# Settlement Source Event Overlay v1 — Dale Proof

## Простой итог

Локальная таблица settlement identity для frozen-47 выросла с `10 MATCH / 1
MISMATCH / 36 UNPROVEN` до `46 MATCH / 1 MISMATCH / 0 UNPROVEN` без
изменения модели или runtime. В `MATCH` попали только event-specific строки с
точным событием, датой, station code/name, resolution source и чистыми
source/timezone checks.

Четыре прежних `UNPROVEN` были не дефектами settlement identity. Для EDDM,
EFHK, EPWA и ZSPD exact official identity доказана, но отдельно ещё не доказана
оперативная-to-finalized parity. Поэтому identity теперь честно `MATCH`, а
decision readiness по-прежнему закрыта независимым защитным gate.

## Что было сломано

1. Frozen audit читал только десять вручную занесённых контрактов и не
   переиспользовал уже сохранённый официальный аудит Polymarket.
2. NOAA/HKO URL мог находиться в тексте правил, а не в Gamma
   `resolutionSource`.
3. `site=UUWW/LTFM/LLBG` терялся при URL normalization.
4. Повторная сборка игнорировала уже сохранённые declared station code/name и
   пыталась заново разобрать сокращённый текст.
5. Sentence splitter обрывал KHOU/MPMG на `William P.` и `Marcos A.`.
6. Полный сетевой отказ мог перезаписать хороший audit строками
   `event_missing`.

## Repair

- Добавлен fail-closed overlay официальных event rows. Нужны exact date,
  source match, timezone match, zero issues и однозначная station/date row.
- Duplicate rows не выбираются через first/last wins.
- NOAA/HKO URLs извлекаются только с известных authoritative domains;
  query `site=` сохраняется.
- Сохранённые declared station code/name передаются вниз без reparsing.
- Неполный новый row не перекрывает ранее доказанный exact contract.
- Rule excerpt сохраняет полный нормализованный блок до 4000 символов.
- Audit publication теперь атомарная. `ALL_EVENTS_MISSING` публикуется только
  как rejected candidate и не заменяет последний хороший snapshot; перед
  успешным обновлением JSON сохраняется как `previous`.
- Settlement identity отделена от operational-to-finalized parity. Неполная
  parity больше не искажает identity, но продолжает блокировать decision
  readiness через `OPERATIONAL_SETTLEMENT_PARITY_UNPROVEN`.

## Dale Proof

### PROVEN

- Fresh official audit: `49 rows`, `49 matches`, `0 mismatch`, `0 missing`,
  publication `PUBLISHED`.
- Frozen-47 identity output: `46 MATCH`, `1 MISMATCH`, `0 UNPROVEN`.
- NOAA contracts retain exact `?site=` station and `Temp` table identity.
- KHOU and MPMG keep the exact saved airport names.
- HKO remains MATCH and cannot be masked by an incomplete overlay row.
- OPKC stays fail-closed with `OFFICIAL_SOURCE_CONTRADICTION`.
- Targeted settlement/source suite: `31 passed`.
- Final full suite: `6036 passed, 29 skipped, 180 subtests`.

### PARTIAL

- This proves settlement-source identity for the exact 22 August events. It
  does not yet prove finalized values or profit.

### NO_EVIDENCE / UNPROVEN

- Operational-to-finalized parity for EDDM, EFHK, EPWA and ZSPD remains
  unproven. Their settlement identity is `MATCH`, but all four keep
  `decision_ready=false`; none gains trading authority from this repair.

### CONTRADICTED

- OPKC rules name Masroor Airbase while the WU URL ending in OPKC represents
  Jinnah International Airport. Automatic settlement remains forbidden.

## Safety

- Local evidence-only patch; Server68 deployment/restart/boundary: `0`.
- Bucket, probability, FULL/SIMPLIFIED, sizing, owner, TP, positions, cohort
  and PnL unchanged.
- Live trading, real orders, risk and Telegram remain off.

## Следующий безопасный шаг

Накопить D+1/D+2 finalized comparisons для четырёх parity gates и доказать
совпадение либо расхождение оперативного и финального источника. Не
разворачивать settlement layer на Server68 до отдельного
backup/boundary/canary решения.
