# Dale Proof — Canonical Core Contracts v1

Дата проверки: 2026-08-20. Этап: Stage 2. Исходный HEAD:
`bb7deb70828bfaed31ff75f495111764d7bcd4b5`.

## Простой итог

Созданы восемь единых read-only контрактов: источник, полномочие источника,
прогрев, выбор корзины, предложение, исполнение, позиция и доказательство.
Они переводят уже существующие канонические карточки в один строгий формат,
но не пересчитывают погоду, не выбирают другую корзину, не меняют owner,
не добавляют фильтры и не влияют на paper-entry.

Stage 2 не установлен как новый runtime producer. Это отдельный воспроизводимый
replay над копиями действующих артефактов. Поэтому Stage 1 Edge Receipt и
действующая forward-когорта продолжили работу без переключения.

## Что изменено

- `config/canonical_core_contracts_v1.json` фиксирует восемь схем, identity и
  frozen-инварианты.
- `work/canonical_core_contracts_v1.py` содержит строгие read-only adapters.
- `work/build_canonical_core_contract_replay_v1.py` воспроизводит карточки и
  проверяет сквозную связь station/date/event/generation/token.
- Неполное `source_received_at_utc` теперь явно получает
  `PARTIAL_MISSING_RECEIVED_AT`, но карточка не исчезает и не становится новым
  торговым отказом.
- `tests/test_canonical_core_contracts_v1.py` закрепляет отсутствие mutation,
  reselection, price selection, lab ownership и новых фильтров.

## Что намеренно не менялось

Формула прогрева, remaining heat, exact-next selector, критерии корзины,
settlement authority, цена/вероятность входа, sizing `$1 / minimum 5 shares`,
TP25/50/90, single owner, replacement, позиции и PnL не менялись. Live trading,
real orders, risk и Telegram выключены. Stage 3 ledger не начат.

## Свежие первичные сигналы

1. Targeted suite:
   `40 passed` для Stage 2 + Edge Receipt + single owner.
2. Полный suite:
   `6179 passed, 29 skipped, 180 subtests passed`.
3. Production replay над свежими копиями Server68:
   `16 cards seen / 16 bundles valid / 0 contract errors`.
4. Canary FACT:
   `2/2` карточки валидны. Корзины `16` и `17`, исходные статусы
   `OWNER_PROPOSAL_READY` и `EXPIRED_SETTLEMENT_AUTHORITY` сохранены.
5. Canary OEJN:
   `5/5` карточек валидны; корзины `35/37/36/38/39` и исходные статусы
   сохранены.
6. SHA-256 входных proposal/owner/Edge файлов до и после replay одинаковы:
   - proposal: `044dfd8dbf17ebf17650fd34bb31536b40cb1c164de8288dd9128bccd8b4d8c5`;
   - owner: `7be118c8bed5ccc0fcb9faabcc8d8df59889aaa32f25447b66ddf356b9a322a4`;
   - Edge: `7985ebed4cf5128839c2f50061d7d7abb493a65bd2641380d88a7c1b19bb3c9f`.
7. Runtime orientation в `2026-08-20T08:30:21Z`:
   `server68`, `/opt/weather-hunt/new-chat`, daily PnL authority
   `paper_strategy_state`.
8. Runtime identity остаётся `374/374 PROVEN`; Stage 2 в runtime manifest не
   добавлялся, потому что runtime switch не выполнялся.
9. Активны прежние Edge, causal, proposal и owner path/timer units. Disk:
   `74%`, свободно `21G`. Failed units при проверке отсутствовали.

## Dale Proof

### PROVEN

- Восемь контрактов определены и проходят строгую валидацию.
- Selector adapter копирует frozen exact-next bucket/token; цена при выборе
  равна `price_used_for_selection=false`.
- Execution получает готовый token и не содержит механизма выбора градуса.
- Replay не меняет proposal board, owner state или Edge state.
- Отсутствующее время получения источника становится видимой диагностикой,
  а не новым фильтром.
- Два canary и полный production replay не изменили исходные статусы и корзины.
- Paper-entry, owner, sizing, TP и forward cohort не затронуты.

### PARTIAL

- Контракты доказаны на текущих 16 естественных карточках и unit/replay
  сценариях, но ещё не являются runtime-шиной между producers. Это намеренная
  граница Stage 2; подключение относится к будущим отдельным этапам.
- Не все старые карточки имеют полный `source_received_at_utc`: 5 из 16 были
  помечены как `PARTIAL_MISSING_RECEIVED_AT`. Данные не выдумывались.

### NO_EVIDENCE / UNPROVEN

- Нет доказательства, что одни контракты повышают прибыль: они только делают
  цепочку однозначной и проверяемой.
- Нет runtime-доказательства dual-write или восстановления из ledger: Stage 3
  не начинался.

### CONTRADICTED

- Нет противоречащих сигналов в заявленном scope Stage 2.

## Boundary и rollback

Техническая boundary:
`CANONICAL_CORE_CONTRACTS_V1_20260820T082905Z`. `runtime_switched=false`.
Узкий snapshot входов и отчётов:
`/private/tmp/polymeteo-stage2-20260820T0900Z`.

Rollback: убрать только Stage 2 registry, adapters, replay, тесты, boundary и
этот документ через отдельный `git revert` Stage 2 commit. Серверный rollback
не нужен: на Server68 ничего Stage 2 не устанавливалось и units не менялись.

## Значение для входов, выходов и прибыли

- Количество paper-входов: не изменилось.
- Выбор корзины: не изменился; новый слой только проверяет и копирует его.
- Исполнение и sizing: не изменились.
- TP и закрытия: не изменились.
- Доказательство прибыли: стало чище, потому что источник → прогрев → корзина
  → предложение → исполнение → позиция → evidence теперь имеют проверяемую
  связь, но новой прибыли этим этапом не доказано.

Следующий безопасный этап — только отдельный Stage 3 immutable ledger с
dual-write/replay, новой boundary и собственными canary. Он не начат.
