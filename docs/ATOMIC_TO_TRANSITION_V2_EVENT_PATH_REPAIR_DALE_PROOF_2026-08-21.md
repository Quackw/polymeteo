# Atomic → Transition V2 event path repair — Dale Proof

## Простой итог

Причиной задержки Милана была не погодная формула и не выбор градуса. Atomic
worker обрабатывал по четыре старых retry раньше новых reached-событий, а
Transition V2 затем пересчитывал весь архив по пятиминутному таймеру. В итоге
причинная карточка могла появиться через 72–100 минут после источника.

Теперь новые неиспытанные события имеют приоритет, burst целиком принимается в
явную очередь, а Transition V2 запускается после готового evidence bundle и
повторно не считает уже известные request IDs.

## Claim

Новая observation-only цепочка должна быстрее доставлять завершённый atomic
bundle в обе Transition V2 shadow-модели, не добавляя фильтр и не влияя на
paper-entry, owner, bucket, sizing, TP или PnL.

Verified scope: локальные regression tests, полный suite, Server68 canary на
архиве из 173 post-boundary bundles и системный event-path canary 21 августа
2026 года. Первый новый естественный bundle после включения именно event-path
ещё не наблюдался.

Verdict: **PARTIAL**.

## Atomic claims

- Fresh request не голодает за полным retry backlog — **PROVEN**: isolated
  burst `6 → process newest 2 + queue 4`; retry canary сохранил четыре pending
  и обработал свежий первым.
- Burst не теряется при process limit 4 — **PROVEN**: ingestion limit 2048,
  durable `queued_requests`, regression tests.
- Пустой atomic cycle не будит Transition V2 — **PROVEN**: Server68 negative
  canary сохранил mtime observer report без изменения и не создал trigger.
- Повторный observer run не пересчитывает архив — **PROVEN**: 172/173 bundles
  были preidentified duplicates; wall time уменьшился примерно с 53 до 3.23 s.
- Завершённый marker запускает observer — **PROVEN**: systemd path canary
  изменил report mtime, service завершился `Result=success`, `NRestarts=0`.
- Первый новый естественный marker проходит полный автоматический path —
  **UNPROVEN**: нужен следующий естественный reached event.
- Нулевое торговое влияние — **PROVEN** в проверенном scope: report и atomic
  state имеют `decision_influence=false`, `paper_entry_allowed=false`,
  `owner_creation_allowed=false`, `orders_sent=false`, `live_changed=false`,
  `risk_changed=false`, `telegram_sent=false`.

## Primary signal

Server68 observer canary: `source_bundle_count=173`, `new_receipt_count=1`,
`duplicate_receipt_count=172`, `preidentified_duplicate_receipt_count=172`,
`paired_scored_count=85`, `probability_output_count=170`, wall `3.23 s`.

## Tests

- Targeted: `37 passed`.
- Full: `5930 passed, 29 skipped, 180 subtests passed`.
- После финальной регистрации manifest: targeted `37 passed`.

## Runtime health

- Atomic queue: `queued=0`, `pending=0`.
- Atomic path, Transition event path и fallback timer: active.
- Runtime identity: `191/191 PROVEN`.
- Failed systemd units: `0` после синхронизации project-source copies.
- Disk: `81%`, 16 GiB free; RAM available 3.1 GiB; swap used 66 MiB.
- Общий topology health остаётся `NO_EVIDENCE` из-за известных
  исследовательских/OOM хвостов, не из-за этого ремонта.

## Boundaries and rollback

1. `server68-atomic-fresh-queue-v1-20260821T183637Z`
   backup: `/opt/weather-hunt/backups/atomic-fresh-queue-v1-20260821T183535Z`.
2. `server68-atomic-observer-trigger-v1-20260821T184332Z`
   backup: `/opt/weather-hunt/backups/atomic-observer-trigger-v1-20260821T184332Z`.
3. `server68-transition-v2-observer-dedup-v1-20260821T184700Z`
   backup: `/opt/weather-hunt/backups/transition-v2-observer-dedup-v1-20260821T184700Z`.
4. `server68-transition-v2-event-path-v2-20260821T184900Z`
   backup: `/opt/weather-hunt/backups/transition-v2-event-path-v2-20260821T184900Z`.

Каждая часть откатывается своим backup. Неудачный ранний path на `latest.json`
был выключен и полностью откатан до v2, потому что пересчёт занимал около 53 s.

## Что намеренно не менялось

Формула погоды, remaining heat, exact-next selector, корзины, sizing, owner,
replacement, TP, действующая cohort, PnL accounting и settlement authority.
Live trading, реальные orders, risk и Telegram выключены.

## Next decisive check

Первый естественный новый максимум после boundary должен создать
`observer_trigger.json`, завершить observer за bounded time и увеличить
`new_receipt_count` без нового paper-entry. До этого автоматический natural
end-to-end результат остаётся `UNPROVEN`, а общий verdict — `PARTIAL`.
