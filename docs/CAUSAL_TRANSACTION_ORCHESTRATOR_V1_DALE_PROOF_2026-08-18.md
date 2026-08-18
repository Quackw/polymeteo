# Dale Proof: Causal Transaction Orchestrator v1

Дата проверки: 2026-08-18

Область: commit chain `f3c0404a..426dfbe9`, server68 paper/shadow canary

## Итоговый вердикт

- Реализация и регрессия: **PROVEN**.
- Forward-only runtime и создание causal paper receipt: **PROVEN**.
- Steady runtime hot-path <= 5 секунд: **PROVEN** для полного service pass
  (`3.667 s`), но end-to-end `last dependency ready -> decision` на следующем
  независимом сигнале пока **PARTIAL**.
- Торговая прибыльность: **UNPROVEN**; обе позиции открыты, official closes и
  realized TP отсутствуют.

## Атомарные claims и прямые сигналы

1. **PROVEN — старый basket selector не ослаблен.** Новый worker вызывает
   существующий `candidate_from_group`; цена не выбирает корзину, разрешён
   только `higher_step_1_yes`. Non-sizing rejection остаётся terminal.
2. **PROVEN — временная зависимость не теряет observation.** Targeted replay
   создаёт `PENDING_DEPENDENCY_CREATED`, затем `ENTRY_FROZEN` после появления
   assessment точного station epoch. TTL 600 секунд / 20 попыток.
3. **PROVEN — оба sizing-only reason совместимы.**
   `order_minimum_not_met` и `one_dollar_ask_not_fully_filled` доходят до того
   же adaptive executor с frozen cap `$5.25`; любая дополнительная причина
   остаётся fail-closed.
4. **PROVEN — нет backfill.** Activation boundary:
   `2026-08-18T13:52:36.997953+00:00`; 14,136 старых IDs зафиксированы как
   compact baseline (`count + SHA-256`). Первые entries имеют causal quotes
   `13:56:44Z` и `13:59:45Z`, то есть строго после boundary.
5. **PROVEN — runtime создаёт реальные forward paper receipts.** Append-only
   journal содержит `ENTRY_FROZEN` для `SBGR 27` и `KLGA 78`; entry total
   `$1.04983533` и `$1.04602782`. Это paper/shadow receipts, не реальные orders.
6. **PROVEN — steady service speed.** После incremental heating index, compact
   baseline, conditional atomic decode и settlement-generation gate два
   последовательных server passes заняли `4.198 s` и `3.667 s`. Последний
   CPU work — около `0.318 s`; CPU cap 10%, MemoryMax 160 MB.
7. **PARTIAL — свежая end-to-end latency.** Два первых entries были готовы во
   время deploy/ремонта и получили `ready_to_decision` 249.789 и 257.786 секунд.
   Поэтому они доказывают entry mechanism, но не доказывают <=5/15 секунд на
   независимом следующем dependency event.
8. **PROVEN — runtime identity.** Local/server SHA-256 совпадают для worker,
   contract, service, path и timer. Path и timer active; service result success,
   exit 0, restarts 0.
9. **PROVEN — safety boundary.** `paper_only=true`, `shadow_only=true`,
   `decision_influence=false`, `orders_sent=false`, `live_changed=false`,
   `risk_changed=false`, `telegram_sent=false` в свежем state.
10. **PROVEN — локальная регрессия.** Targeted: `29 passed`. Полный suite:
    `6043 passed, 29 skipped, 0 failed, 180 subtests passed`.

## Ограничения доказательства

- Два open legs нельзя объявлять победами, прибылью или official result.
- Их нельзя складывать с Cycle 4/5/6, generic reopen, HKO или другими
  пересекающимися стратегиями.
- Четыре failed units server68 существовали вне нового canary и не были им
  изменены; это отдельный operational хвост.
- Статус latency поднимается с PARTIAL только после следующего свежего
  direct-ready или pending->ready receipt с causal timestamp <=15 секунд.

## Rollback capsule

- Первичный backup:
  `/opt/weather-hunt/backups/causal-transaction-orchestrator-f3c0404a-predeploy`
- State/worker backups перед оптимизациями:
  `/opt/weather-hunt/backups/causal-transaction-orchestrator-b13cbb00-predeploy`
  и
  `/opt/weather-hunt/backups/causal-transaction-orchestrator-53d9da3e-predeploy`
- Rollback не требует изменения старых когорт: остановить только новые path,
  timer и service, затем восстановить worker/unit/state из выбранного backup.
