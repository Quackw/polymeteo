# Kuala Lumpur REHEAT economic freeze v1 — Dale Proof

Дата проверки: `2026-08-21`.

## Простой итог

Новая `REHEAT_REVERSAL_YES` больше не может занять экономическое место
`station-day` или открыть новую бумажную позицию. При этом её карточка не
исчезает: в отклонённой строке остаются быстрый максимум, строгий максимум,
точный token следующей корзины и hash причинного стакана. Старые позиции не
переписаны и продолжают обычное сопровождение до закрытия.

Это техническая заморозка ошибочной ранней линии, а не новая погодная формула
и не разрешение быстрому источнику самостоятельно торговать.

## Claim

После технической boundary `REHEAT_REVERSAL_YES` сохраняется как причинное
наблюдение, но не создаёт новых экономических позиций; существующая paper
когорта, деньги, bucket, sizing, owner, TP и Transition V2 не меняются.

## Verified scope

- local branch: `codex/missed-ledger-projection-v1`;
- HEAD: `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d` с сохранённым dirty package;
- Server68: `/opt/weather-hunt/new-chat`;
- installed code SHA-256:
  `a5be1ce85f22fd04c1d3e4f14221953079bd8209f6bfaf91e40df8340cbffcfb`;
- boundary:
  `server68-kuala-lumpur-reheat-economic-freeze-v1-20260821T130321Z`;
- backup:
  `/opt/weather-hunt/backups/kuala-lumpur-reheat-economic-freeze-v1-20260821T130028Z`.

## Atomic claims

### PROVEN — новая REHEAT-позиция не открывается

- owning gate добавляет явную причину
  `reheat_reversal_economic_entry_disabled_pending_forward_proof`;
- локальный regression test создал полностью исполнимый synthetic WMKK
  candidate и получил `0` positions / `0` actions;
- два изолированных Server68 canary на копии state дали `new_actions=0`;
- первый естественный cycle `13:02:20Z—13:02:47Z` завершился `success`, увидел
  `80` REHEAT-кандидатов с новой причиной и создал `0` действий.

### PROVEN — быстрое наблюдение не потеряно

- rejected receipt хранит `operational_running_daily_max_c`,
  `strict_running_daily_max_c`, `current_temp_c` и
  `fast_source_decision_influence=false`;
- та же строка хранит exact target token и book hash;
- первый server canary показал видимый REHEAT example с weather context, token
  и book hash.

### PROVEN — существующая когорта и деньги не переписаны

- до/после: active `108→108`, closed `463→463`;
- cash `$29.45596478→$29.45596478`;
- realized paper PnL `-$2.60676522→-$2.60676522`;
- SHA набора active position IDs не изменился:
  `184ed182...4105`;
- отдельный regression test сохраняет существующую REHEAT-позицию
  closeout-only.

### PROVEN — локальная regression boundary чистая

- focused scope: `71 passed`;
- full repository suite:
  `5908 passed, 29 skipped, 180 subtests passed`;
- `git diff --check` и server `py_compile` прошли.

### PARTIAL — общий runtime identity всего Server68

Узкий installed code SHA и оба изменённых manifest links совпадают. Однако
полный canonical manifest audit сейчас воспроизводит `389/411` present hashes:
`22` посторонних runtime paths уже расходятся с сохранёнными ожиданиями.
Ремонт изменил только operator file и два manifest hash links, поэтому эти
расхождения не относятся к REHEAT-коду, но прежнее широкое утверждение
`397/397 PROVEN` сейчас повторить нельзя. Этот хвост требует отдельного
read-only identity audit и не должен смешиваться с торговой моделью.

### UNPROVEN — торговая эффективность новой политики

Техническая блокировка доказана. Нужен новый естественный post-boundary WMKK
reached/exact-next случай и позднее официальный итог, чтобы оценить, помогла ли
политика прибыли. Скриншот `33°C 100%` не заменяет official settlement или
realized paper TP.

## Verdict

`PROVEN` для узкой экономической заморозки REHEAT, сохранения наблюдений и
нулевого влияния на существующую paper-когорту.

`PARTIAL` для общего runtime identity из-за 22 старых manifest drift paths.

`UNPROVEN` для будущей торговой эффективности до нового естественного случая.

## Safety

- быстрый источник не получил торговых полномочий;
- formula/remaining heat/source authority не менялись;
- exact-next/bucket не менялись;
- sizing/normalization не менялись;
- owner/replacement/TP/PnL accounting не менялись;
- FULL_CONTROL/SIMPLIFIED_SHADOW не менялись;
- live/orders/risk/Telegram выключены;
- production state не откатывался и не заменялся canary state.

## Rollback

Восстановить из backup только:

- `core/operator_paper_portfolio_v1.py`;
- `config/runtime_canonical_entrypoints_manifest.json`;
- `config/runtime_code_identity_manifest.json`.

Сохранённый pre-state предназначен для сравнения. Его нельзя накатывать поверх
более свежего естественного runtime state без отдельного доказанного отката.
