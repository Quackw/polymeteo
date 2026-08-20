# WU Source Reconciliation v1 — Dale Proof

## Простой итог

Тема оперативного источника закрыта как полный read-only измерительный цикл:
каждый текущий опрос сохраняется, D+1/D+2 история финализируется, а единая
карточка автоматически сопоставляет оперативный максимум, точные почасовые
наблюдения, окончательную WU-историю и официальный исход.

Карточка различает: пропущенный короткий пик, последующую коррекцию источника,
конфликт station identity, расхождение final history с official outcome,
ожидание финала и отсутствие старого all-poll архива. Она не выбирает сторону,
не блокирует paper-entry и не меняет корзину, размер, owner или TP.

## Boundary и runtime

- Ветка/HEAD до ремонта: `codex/foundational-owner-repairs` / `db3fe8c6`.
- Server68: `/opt/weather-hunt/new-chat` → release
  `/opt/weather-hunt/releases/20260817T2022Z`; mutable outputs находятся в
  `/opt/weather-hunt/state/server68/outputs`.
- Первый успешный runtime receipt и техническая boundary:
  `2026-08-20T11:40:45.196741+00:00`.
- Backup:
  `/opt/weather-hunt/backups/wu-source-reconciliation-v1-20260820T1139Z`.
- Timer `weather-wu-source-reconciliation-v1.timer` active/enabled.
- Service: result success, exit 0, restarts 0; peak около 43 MB, CPU около
  0.54 s на проход.

## Два canary

Оба прохода построили одинаковые 136 station-day:

- `46 AWAITING_FINAL_HISTORY` — сегодняшние естественные дни ждут D+1/D+2;
- `90 NO_OPERATIONAL_POLLS` — 18–19 августа появились до включения all-poll
  journal и не выдаются за forward-доказательство;
- `0` identity/history contradictions.

Шэньчжэнь корректно использует доказанную связь query identity
`ZGSZ:9:CN` с backend observation `45035`; это больше не ложный конфликт.

## Dale Proof

Claim: оперативный источник доведён до воспроизводимого read-only цикла,
который показывает причины расхождения и не влияет на paper lifecycle.

- **PROVEN — реализация:** один builder читает четыре существующих источника и
  пишет только `outputs/wu_source_reconciliation_v1/latest.json|md`.
- **PROVEN — классификация:** targeted tests покрывают aligned, missed poll,
  source correction, identity mismatch, official divergence, awaiting final и
  idempotence.
- **PROVEN — fail-open/non-influence:** safety сохраняет
  `decision_influence=false`, `fail_open_for_paper_entry=true`; unit не имеет
  доступа к owner/execution outputs.
- **PROVEN — runtime:** два server68 canary success; station-day payload
  совпал; owner-state SHA-256 остался
  `9456083f...117d39`, proposal-board SHA-256 — `32d00844...51222`.
- **PROVEN — архивный контракт:** all-poll daily journals добавлены в
  существующий bounded archive; dry-run завершился с `error_count=0`.
- **PARTIAL — фактическая точность по новым дням:** окончательная проверка
  сегодняшних 46 дней возможна только после естественной D+1/D+2 истории.
- **UNPROVEN — торговая прибыльность:** reconciler не является моделью или
  profit evidence и намеренно не может её доказать.
- **CONTRADICTED:** нет внутри нового контура.

## Проверки

- Связанный scope: `141 passed`.
- Финальный полный suite до узкой physical-path systemd коррекции:
  `6203 passed, 29 skipped, 180 subtests passed`.
- После physical-path коррекции targeted runtime/systemd tests зелёные;
  `git diff --check` clean.
- Новые пять runtime identity entries: `PROVEN`. Общий identity остаётся
  `BROKEN 383/386` из-за трёх старых Edge Receipt mismatch, не созданных этим
  ремонтом.
- Два старых health-unit остаются failed из-за устаревшего общего
  `PAPER_EVIDENCE_HEALTH`; collector/reconciler success. Это отдельный
  существующий health/identity хвост.
- Disk 77% (около 19 GiB свободно), RAM available около 2.3 GiB. Swap вырос до
  примерно 975 MiB во время общего server health/audit; reconciler ограничен
  `MemoryMax=96M` и наблюдался около 43 MB.

## Rollback

Остановить/disable только `weather-wu-source-reconciliation-v1.timer`, удалить
только новый unit/tmpfiles contract и восстановить затронутые manifests/archive
config из backup. Не заменять mutable source, owner, positions или paper state.

Live trading, real orders, risk automation и Telegram не включались.
