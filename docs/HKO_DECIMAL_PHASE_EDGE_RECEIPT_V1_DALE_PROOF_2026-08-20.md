# HKO decimal-phase Edge Receipt v1 — Dale Proof, 20 августа 2026

## Простой итог

Гонконг теперь не теряет десятичную часть официального оперативного максимума.
Edge Receipt сохраняет, например, `29.7°C` как достигнутую корзину `29°C`,
расстояние `0.3°C` до `30°C`, местную фазу дня и состояние движения температуры.
Одновременно записываются YES и NO достигнутой и следующей корзин. Карточка
ничего не выбирает, не создаёт позицию и не занимает station-day.

## Что изменено

- существующий `work/build_edge_receipt_v1.py` читает append-only HKO archive;
- для каждого нового HKO состояния сохраняются current/max, delta, decimal
  fraction, distance-to-next и одна из фаз `BEFORE_12`, `12_TO_14`, `AFTER_14`;
- движение различается как `NEW_DECIMAL_HIGH`, `COOLING_FROM_HIGH`,
  `REHEATING_BELOW_HIGH` или `PLATEAU`;
- HKO остаётся settlement station, VHHH — только поддерживающий контекст;
- четыре market roles одной atomic generation сохраняются без выбора стороны:
  `YES_REACHED_EXACT`, `NO_REACHED_EXACT`, `YES_EXACT_NEXT`, `NO_EXACT_NEXT`;
- старые строки не backfill-ятся в forward proof; чтение продолжается с EOF;
- ошибка identity даёт `RECEIPT_ERROR`, но `paper_entry_blocked=false`.

## Что намеренно не менялось

Формула прогрева, remaining heat, exact-next selector, settlement authority,
ценовые проверки, minimum five/adaptive sizing, owner, replacement, TP25/50/90,
позиции и действующая cohort не менялись. Live/orders/risk/Telegram выключены.

## Проверки

- HKO/Edge targeted: `83 passed`;
- полный suite: `6205 passed, 29 skipped, 180 subtests passed`;
- `git diff --check`: clean;
- systemd verify: passed;
- runtime identity: `PROVEN 386/386`;
- service: success, exit 0, restarts 0;
- два изолированных canary:
  1. `29.7 -> reached29 / next30 / distance0.3`, owner/position false;
  2. unconfirmed source-day -> visible `RECEIPT_ERROR`, paper entry not blocked.

## Dale Proof

### PROVEN

- decimal floor, next boundary and local phase are stored correctly;
- cooling and reheating are separate states;
- both YES and NO sides are observed without selecting one;
- receipt cannot own a station-day or create a position;
- receipt failure is fail-open for canonical paper entry;
- production code and unit are identity-proven.

### PARTIAL

- Первые две естественные строки после установки были получены уже после
  boundary, но их observation time был ещё `13:00 UTC`, раньше boundary
  `13:02:15 UTC`; поэтому они честно остались `HISTORICAL_DIAGNOSTIC`.
  Первый естественный `FORWARD` receipt требует следующего HKO observation.
- First reprice и official outcome будут заполнены только будущими событиями;
  сегодняшняя графическая линия сама по себе не является исполнимым TP.

### NO_EVIDENCE

- Новый receipt пока не доказывает прибыль или правильную сторону сделки.
- Не доказано, что близость `.7/.8/.9` к следующей границе сама по себе должна
  разрешать YES или NO.

### CONTRADICTED

- Нет.

## Runtime и rollback

- Boundary: `2026-08-20T13:02:15.970082+00:00`.
- Backup: `/opt/weather-hunt/backups/hko-decimal-phase-edge-v1-20260820T1305Z`.
- Rollback: вернуть Edge code, unit и оба identity manifest из backup,
  выполнить daemon-reload и запустить только Edge service. Mutable owner,
  proposal и HKO archive не заменять.

## Значение для входов и прибыли

Количество paper-входов, выбор корзины, размер и TP не изменились. Улучшилось
доказательство: для будущих HKO случаев станет видно, где температура реально
остановилась внутри градуса, где откатилась и где начала повторно нагреваться,
а также какие YES/NO стаканы существовали в тот же момент. Это база для
отдельной будущей forward-гипотезы, а не скрытый новый фильтр сегодня.
