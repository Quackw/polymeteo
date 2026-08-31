# Dale Proof: готовность наблюдателя и хранения перед днём 21 августа

## Простой итог

Устранён повторяющийся OOM причинного наблюдателя. Причиной был не недостаток
общей RAM и не погодная формула, а безграничный восстановимый кэш heating-эпох
в sealed state: 17 351 строк, state 45 MB и cgroup peak до лимита 192 MB.

Перед каждым штатным циклом новый compactor оставляет в state только epochs,
которые ещё нужны незавершённым jump observations. Append-only heating journal
не изменяется и остаётся источником восстановления.

## Что изменено

- Добавлен `work/compact_causal_orchestrator_heating_cache_v1.py`.
- Добавлен systemd `ExecStartPre` только для
  `weather-causal-transaction-orchestrator-v1.service`.
- Boundary:
  `server68-causal-orchestrator-cache-compaction-v1-20260821T0605Z`.
- Backup:
  `/opt/weather-hunt/backups/causal-orchestrator-cache-compaction-v1-20260821T0605Z`.

## PROVEN

- Временный canary: cache 17 351→0, state 45 MB→1.7 MB, обычный цикл 3.15 s,
  maximum RSS около 70 MB, exit 0.
- Два production canary: success, memory peak 59.6 MB и 58.8 MB, swap 0.
- Два последующих естественных path-cycle завершились успешно без OOM.
- До и после: 224 opportunities, 0 pending, один и тот же opportunities hash
  `34e4fc51a1f68c41caee89b3d41c82a9cedadb039f7dd6e5e42489bcb315ca6f`.
- Runtime identity: 396/396 `PROVEN`; topology больше не содержит `BROKEN`.
- Targeted tests: 90 passed.
- Path, timer, archive timer и executor pull timer активны.
- Архиватор apply: 0 candidates, 0 errors, 0 retryable. Старые допустимые
  закрытые файлы не забыты.
- Executor publish/pull свежий, sync `ok`, live trading allowed false,
  shadow-only true.

## PARTIAL

- Общий health — `NEEDS_EVIDENCE`, а не зелёный. Topology сохраняет OOM-факты
  предыдущих 24 часов до истечения окна.
- Executor minute state `degraded` только из-за partial city `HKO`; sync свежий,
  память healthy, stale/failed cities отсутствуют.
- Диск около 82%, свободно около 15 GB. Ротация исправна, но сегодняшний hot
  journal ещё нельзя архивировать.

## NO_EVIDENCE

- До чистого 24-часового окна нельзя утверждать семидневную стабильность.
- Прогноз диска до UTC-полуночи остаётся warning; фактический critical threshold
  не достигнут.

## Что намеренно не менялось

Формула прогрева, remaining heat, source authority, exact-next, YES/NO, owner,
sizing, cost cap, TP, cohort и settlement. Live, orders, risk и Telegram не
включались.

## Rollback

Остановить path проблемной службы, вернуть state и прежний service/drop-ins из
backup, выполнить `daemon-reload`, запустить один canary и снова включить path.
Append-only journals для восстановления сохранены.
