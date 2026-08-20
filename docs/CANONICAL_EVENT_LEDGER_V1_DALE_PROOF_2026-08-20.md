# Dale Proof — Canonical Event Ledger v1

Дата: 2026-08-20. Stage 3. Исходный HEAD:
`2b419874bcf1dd77c460c74e02cd8b986a4d41e0`.

## Простой итог

На Server68 включён отдельный append-only журнал канонической paper-цепочки.
Он зеркалит уже записанные proposal, owner decision, position и Edge evidence,
но не является owner, не выбирает корзину, не меняет старое состояние и не
может остановить paper-entry.

Старый owner остаётся единственным главным путём. Новый журнал — вторая запись
после него и основа для будущего воспроизводимого восстановления. Stage 4 не
начат.

## Что изменено

- Добавлен контракт `CANONICAL_EVENT_LEDGER_V1`.
- Добавлен append-only daily journal, compact state/projections и replay.
- Event ID детерминирован типом, entity identity и payload hash.
- Повторный запуск не добавляет событие повторно.
- Baseline фиксируется как `HISTORICAL_BASELINE` и не пригоден для profit proof.
- Только изменения после boundary получают `FORWARD`.
- Proposal, owner decision, position и evidence хранятся раздельно.
- Realized paper TP и official settlement остаются разными полями; combined PnL
  отсутствует.
- Lab proposals не входят в canonical projections.
- Ошибка создаёт `LEDGER_ERROR` с `paper_entry_blocked=false`.

## Что намеренно не менялось

Heating formula, remaining heat, exact-next selector, basket rules, authority,
price/probability filters, sizing, owner, replacement и TP25/50/90 не менялись.
Owner/Edge не импортируют и не читают ledger. Live, orders, risk и Telegram
остаются выключенными.

## Первичные сигналы

- Связанный targeted suite: `103 passed`.
- Полный suite: `6187 passed, 29 skipped, 180 subtests passed`.
- Локальный replay свежей production-копии:
  `147` baseline events, второй проход `0`, replay `147` unique,
  `0` duplicates, compact state match=true.
- Server baseline canary после boundary:
  `150` events = 17 proposals + 27 owner decisions + 12 positions + 94 evidence.
- Второй server canary: `events=0`, `appended=0`.
- Server replay: `150` unique, `0` duplicate IDs,
  `matches_compact_state=true`.
- Service canary: result=success, exit=0, restarts=0.
- Proposal/owner/Edge SHA-256 до и после отдельного ledger service canary
  совпали byte-for-byte.
- Runtime identity после установки: `382/382 PROVEN`.
- Ledger path и timer active; owner path и Edge path active.
- RAM available около `2.6 GiB`; swap `243 MiB / 2 GiB`; disk `74%`, свободно
  `20 GiB`; новых kernel OOM после активации ledger: `0`.
- Topology остаётся `NO_EVIDENCE` из-за старого 24-hour OOM/resource окна, но
  canonical mismatch=0, not registered=0, failed last run=0,
  shared write targets=0.

## Dale Proof

### PROVEN

- Journal append-only в заявленном Stage 3 scope: runtime пишет только новые
  deterministic events в отдельный daily JSONL.
- Idempotency: повторный локальный и серверный проход добавил 0; дубликатов 0.
- Replay восстанавливает все четыре projections и совпадает с compact state.
- Runtime не загружает весь journal на каждом цикле; использует compact hashes,
  а текущий daily journal читает только для crash-retry duplicate suppression.
- Старый proposal/owner/Edge state не переписывается.
- Нет reverse dependency: paper lifecycle продолжает работу без ledger.
- Исторический baseline не стал forward profit evidence.
- PnL-линии и labs не смешаны.

### PARTIAL

- Технический dual-write/mirror и восстановление доказаны. Первый естественный
  post-boundary owner/position change ещё не появился; поэтому естественная
  FORWARD event delivery пока ожидается.
- Первый `systemd-tmpfiles --create` был остановлен существующим symlink owner
  layout. Код не запускался. Output directory безопасно создан узким
  `install -d`, после чего оба canary прошли. Это не влияет на ledger data, но
  tmpfiles portability остаётся известным runtime ограничением этого release.

### NO_EVIDENCE / UNPROVEN

- Журнал сам по себе не доказывает увеличение прибыли.
- Не доказано переключение Proposal Ledger или owner на journal; это и не
  входило в Stage 3. Stage 4 не начат.

### CONTRADICTED

- Нет противоречащих сигналов внутри проверенного Stage 3 scope.

## Boundary, backup и rollback

- Boundary: `2026-08-20T08:44:02.763627+00:00`.
- Backup:
  `/opt/weather-hunt/backups/canonical-event-ledger-v1-20260820T085000Z`.

Rollback: отключить только
`weather-canonical-event-ledger-v1.path` и `.timer`; journal/state сохранить,
а два runtime manifests вернуть из backup. Owner, proposal board, Edge,
positions и действующую cohort не откатывать — они не менялись.

## Значение для входов, выходов и прибыли

- Paper-входы: не больше и не меньше.
- Корзина: без изменений.
- Исполнение/sizing: без изменений.
- TP/official close: без изменений.
- Доказательство результата: стало воспроизводимым; теперь можно восстановить
  цепочку состояний и увидеть, где именно она изменилась. Новая прибыль этим
  этапом не создана и не объявляется.

Следующий безопасный этап — Stage 4 Canonical Proposal Ledger, только отдельной
boundary после появления и проверки первого естественного FORWARD ledger event.
