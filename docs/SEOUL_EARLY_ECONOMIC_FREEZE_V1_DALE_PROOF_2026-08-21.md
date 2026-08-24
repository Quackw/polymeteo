# Seoul early economic freeze v1 — Dale Proof

Дата проверки: `2026-08-21`.

## Простой итог

Повторяющийся класс ошибки Сеула закрыт технически: производные ранние линии
`EXPERIMENTAL_PRE_HIT_NEXT_YES` и `PRE_HIT_NEXT_BUCKET_NO` продолжают сохранять
погоду, вероятность и причинный стакан, но больше не могут открыть новую
бумажную позицию. Ранее открытые позиции не удалены и сопровождаются до
официального закрытия.

Поздняя подтверждённая reached/exact-next логика, включая `POST_PEAK_UPPER_NO`,
не менялась. Её первый новый естественный случай после boundary остаётся
отдельной forward-проверкой.

## Claim

После технической boundary ранний производный градус не создаёт новую
экономическую позицию, существующие позиции и бухгалтерия сохраняются, а
погодная модель, bucket, sizing, TP и Transition V2 shadow models не меняются.

## Verified scope

- локальный worktree `codex/missed-ledger-projection-v1`, HEAD
  `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d` с намеренно dirty package;
- Server68 `/opt/weather-hunt/new-chat`;
- кодовый SHA-256 `core/operator_paper_portfolio_v1.py`:
  `590690d62b806ba1af48872dbc99c408667f2e0b5592278fc44b27a8177fed57`;
- boundary:
  `server68-seoul-early-economic-freeze-v1-20260821T124211Z`.

## Atomic claims

### PROVEN — ранняя производная линия не открывает новую позицию

- `experimental_candidate_gate` добавляет видимую причину
  `early_forecast_value_economic_entry_disabled` обеим производным ранним
  стратегиям.
- Синтетический Seoul/RKSI canary сохранил кандидата в `REJECTED`, создал
  `0` позиций и `0` действий.
- Два Server68 canary на свежих production inputs дали `early_disabled=2` и
  `actions=0`.
- Первый естественный operator cycle после установки также завершился
  `Result=success`, `new_actions=0`, `early_disabled=2`.

### PROVEN — старые позиции и деньги не переписаны

- До/после natural cycle: active `108→108`, closed `463→463`.
- Cash остался `$29.45596478`.
- Realized experimental paper PnL остался `-$2.60676522`.
- Position IDs в двух canary совпали; regression test отдельно сохраняет
  существующую раннюю позицию для closeout-only.

### PROVEN — runtime identity совпадает

- Runtime identity audit: `397/397 PROVEN`.
- Server code SHA совпадает с обновлёнными manifests.

### PROVEN — локальная regression boundary чистая

- Targeted: `68 passed`.
- Manifest/closure focused: `43 passed`.
- Full suite: `5906 passed, 29 skipped, 180 subtests passed`.
- `git diff --check` и `py_compile` прошли.

### PARTIAL — поздняя reached/exact-next линия продолжает давать правильные сделки

Код поздней линии не менялся, и локальные соседние tests зелёные. Но после
новой boundary ещё не появился новый естественный RKSI reached-кандидат,
который одновременно доказал бы поздний вход и отсутствие раннего владельца.

### UNPROVEN — официальный итог Seoul 2026-08-21

Официальный settlement ещё не опубликован. Open executable mark ранних и
поздних позиций не является realized или official PnL.

## Verdict

`PROVEN` для технического economic freeze и отсутствия побочных изменений.

`PARTIAL` для торговой эффективности: нужен первый новый естественный
post-boundary RKSI reached/exact-next случай и его дальнейший официальный итог.

## Safety

- formula/remaining heat/source authority не менялись;
- bucket/exact-next не менялись;
- sizing/normalization не менялись;
- owner/replacement/TP не менялись;
- FULL_CONTROL/SIMPLIFIED_SHADOW не менялись;
- live/orders/risk/Telegram не включались;
- сервисы вручную не перезапускались.

## Backup и rollback

Backup:
`/opt/weather-hunt/backups/seoul-early-economic-freeze-v1-20260821T124211Z`.

Rollback: восстановить из backup только
`core/operator_paper_portfolio_v1.py` и два runtime manifest. State не
откатывать поверх новых естественных данных.

