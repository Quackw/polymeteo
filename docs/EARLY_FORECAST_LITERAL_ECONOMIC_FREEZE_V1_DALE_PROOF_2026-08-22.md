# EARLY_FORECAST_VALUE literal economic freeze v1 — Dale Proof

Дата технической границы: `2026-08-22T11:00:40Z`.

## Простой итог

Найдена и закрыта точная дыра владельца: предыдущий Seoul freeze запрещал
экономические действия двум производным ранним стратегиям, но не буквальной
legacy-стратегии `EARLY_FORECAST_VALUE`. Поэтому она продолжала создавать
новые paper-позиции после заявленной широкой границы.

Теперь буквальная стратегия, её две производные линии и
`REHEAT_REVERSAL_YES` сохраняют погоду, вероятность, токен, стакан и возможный
результат, но получают видимую причину
`early_forecast_value_economic_entry_disabled` и не создают новую позицию.
Ранее открытые позиции не удалены, не закрыты и не переписаны; они остаются в
обычном closeout/mark/official-settlement lifecycle.

## Причина

`EARLY_FORECAST_VALUE_ECONOMIC_DISABLED` содержал только:

- `EXPERIMENTAL_PRE_HIT_NEXT_YES`;
- `PRE_HIT_NEXT_BUCKET_NO`.

Буквальный идентификатор `EARLY_FORECAST_VALUE` отсутствовал. V2 contract уже
возвращал ему `OBSERVATION_ONLY`, но отдельный legacy operator portfolio не
использовал этот contract как единую экономическую границу.

## Repair

В `core/operator_paper_portfolio_v1.py` буквальный
`EARLY_FORECAST_VALUE` добавлен в существующий список экономически запрещённых
ранних стратегий. Никакой новый погодный, ценовой или вероятностный фильтр не
добавлен.

Добавлены regression tests:

1. буквальная карточка остаётся видимой, но создаёт `0` positions/actions;
2. старая буквальная позиция сохраняет position ID, principal и closeout-only
   lifecycle.

## Доказательство до установки

Копия текущих production inputs/state на новом коде:

- active `137 → 137`, совпадение IDs `true`;
- closed `479 → 479`;
- cash `$16.66647806 → $16.66647806`;
- realized paper PnL `$19.96064811 → $19.96064811`;
- new actions `0`;
- `91` текущая ранняя карточка получила видимый economic freeze.

## Production canary

Первый ручной Server68 cycle после boundary:

- service `Result=success`, `ExecMainStatus=0`;
- active `137`, closed `479`;
- cash `$16.66647806`;
- realized paper PnL `$19.96064811`;
- new actions `0`;
- `94` ранние карточки видимы с причиной экономического запрета;
- active и closed position IDs совпадают с backup;
- runtime identity `203/203 PROVEN`.

Это доказывает технический freeze на текущих данных. Forward gate остаётся
`0/2`: нужны два новых независимых station-day, появившихся после boundary;
старые карточки 22 августа в этот счёт не включаются.

## Tests

- targeted: `81 passed`;
- py_compile и diff check: passed;
- full: `6005 passed, 29 skipped, 180 subtests`, один несвязанный отказ
  `test_predecision_or_one_sided_book_waits_with_full_attempt_lineage`;
- отказ time-sensitive: искусственное решение `10:00Z` к моменту запуска уже
  вышло за пяти минутное окно и стало `EXPIRED`. Его не меняли в рамках узкого
  ремонта.

## Server/runtime health

- disk `/`: `78%`;
- RAM available: около `2.7 GiB`;
- swap used: около `44 MiB`;
- operator service success;
- два уже существовавших failed units остаются видимыми:
  `weather-hunt-healthcheck.service` и
  `weather-weatherbuck-early-paper.service`; они не вызваны этим repair и не
  скрывались.

## Boundary / backup / rollback

- boundary:
  `server68-early-forecast-literal-freeze-v1-20260822T110040Z`;
- backup:
  `/opt/weather-hunt/backups/early-forecast-literal-freeze-v1-20260822T1100Z`.

Rollback: восстановить из backup только
`core/operator_paper_portfolio_v1.py` и два runtime manifest. Не откатывать
`state.json` поверх новых естественных closeout/settlement данных.

## Не менялось

- прогноз и погодные источники;
- FULL/SIMPLIFIED и Transition V2;
- exact-next/bucket/thresholds;
- sizing/normalization;
- TP/mark/settlement существующих позиций;
- owner/replacement остальных линий;
- действующая cohort и PnL accounting;
- live trading, orders, risk и Telegram остаются выключенными.

## Verdict

- технический literal owner freeze: `PROVEN`;
- сохранность старых позиций/бухгалтерии: `PROVEN`;
- два новых независимых natural station-day: `NEEDS_EVIDENCE (0/2)`.
