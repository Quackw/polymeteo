# Missed Opportunity Ledger Projection v1 — Dale Proof

## Простой итог

Research-журнал `missed_opportunity_shadow_v1` снова работает и больше не
перечитывает 787 МиБ старой истории три раза на каждом запуске. Старый ledger
запечатан без удаления, новый active ledger остаётся append-only, а рабочее
состояние хранится в индексированной SQLite-проекции.

Для paper-входов и прибыли ничего не изменилось: этот observer не выбирает
корзину, не создаёт позицию, не занимает station-day и не влияет на canonical
owner. Ремонт возвращает видимость упущенных случаев и не добавляет фильтров.

## Что было до ремонта

- ledger: `825622619` байт, `427562` валидные строки, `16687` фактических
  candidate-path;
- один полный проход: около `35.48 s`;
- один hourly run делал три полных прохода, то есть не менее `106.44 s` до
  обработки нового хвоста;
- service имел `TimeoutStartSec=120` и регулярно завершался timeout;
- входной Airport journal уже имел offsets, поэтому потеря данных не доказана,
  но задержка обработки была доказана.

## Что изменено

1. Старый ledger запечатан как
   `ledger.sealed.20260820T1635Z.jsonl`.
2. Его SHA-256:
   `c44457e41ae5e8419a6917e6ea3c7ce4e993b9f1dd3d433e233fa0b48badb8bd`.
3. Создана SQLite-проекция v2 с:
   - последним fingerprint для прежней дедупликации;
   - отдельным фактическим ключом
     `station/date/event/strategy/token/side/bucket`;
   - первой representative и первой proven executable строкой;
   - индексом ещё не закрытых settlement-path;
   - компактными дневными строками только для счётчиков;
   - active-ledger offset для восстановления после обрыва.
4. Новый `ledger.jsonl` содержит только post-boundary active tail.
5. Source offset теперь фиксируется сразу после durable записи в active ledger
   и projection. Timeout отчёта больше не заставляет повторно перерабатывать
   тот же большой source-хвост.
6. Добавлен отдельный offline replay builder.
7. MemoryMax поднят с `192M` до `256M` после измерения: при `192M` cgroup
   постоянно упирался в reclaim; прямой compact-report имеет max RSS около
   `160080 KiB`. Это ресурсный headroom после устранения rescans, а не замена
   архитектурного ремонта увеличением RAM.

## Что намеренно не менялось

- heating и remaining heat;
- exact-next selector и bucket rules;
- цена или вероятность как gate;
- `$1 / minimum 5 shares` sizing;
- settlement authority;
- TP25/50/90;
- single owner, positions и replacement;
- действующие и исторические model cohorts;
- live trading, orders, risk и Telegram.

## Проверки

### Локально

- targeted missed-opportunity/systemd suite: `24 passed`;
- полный suite этой detached worktree: `5650 passed, 29 skipped, 180 subtests`,
  `126 failed` из-за отсутствующих legacy config-файлов и трёх уже
  существовавших station-card несовпадений; ни одно падение не относится к
  missed-opportunity projection.

### Replay и canary

- legacy daily report SHA-256:
  `5298998c5ee8d339ad7cbe2659c9c562aad5fd01610326c91b17896418cfebfc`;
- projection daily report SHA-256: тот же;
- isolated recovery active ledger: success, `89.139 s`;
- isolated повторный hot-run: success, `42.628 s`, новых строк `0`;
- production canary 1: success, одна новая source-запись, `317` оценок,
  `119` material rows, `198` unchanged suppressed;
- production canary 2: success, одна новая source-запись, `317` оценок,
  `130` material rows, `187` unchanged suppressed;
- settlement transition candidates на обоих production canary: `0`, то есть
  закрытые переходы больше не пересобирались пачкой;
- runtime identity после узкой серверной правки: `387/387 PROVEN`;
- timer возвращён в active.

Две промежуточные v1-попытки честно завершились timeout во время catch-up.
Они доказали crash-recovery gap и привели к переносу durable offset до report.
Неудачная v1 projection/state сохранена в backup, но не используется.

## Dale Proof

### PROVEN

- immutable archive полностью сохранён и имеет воспроизводимый SHA/row count;
- старый и новый daily report семантически идентичны на frozen archive;
- active-ledger recovery работает;
- повторный hot-run не создаёт дубликатов;
- два production canary успешны внутри 120 секунд;
- runtime identity `387/387 PROVEN`;
- observer остаётся paper/shadow-only и не имеет consumer path в owner;
- live/orders/risk/Telegram выключены.

### PARTIAL

- общий topology остаётся `BROKEN`: три несвязанные службы имеют старые
  OOM/exit/timeout состояния в 24-часовом окне;
- полный локальный suite не зелёный из-за неполного состава этой detached
  worktree; repair-targeted scope зелёный;
- steady-state рост active ledger требует наблюдения после полуночной ротации.

### NO_EVIDENCE / UNPROVEN

- что этот observer улучшает торговую прибыль;
- что research counterfactual PnL является canonical PnL;
- официальный profit proof до independent closes.

### CONTRADICTED

- что можно было безопасно решить проблему только большим timeout;
- что JSON-проекция достаточно компактна: первый вариант занимал `118M` и
  около `455572 KiB` RSS;
- что legacy `candidate_path_id` всегда уникален: шесть путей слипались до
  перехода на фактический семиполевой identity.

## Boundary, backup и rollback

- техническая activation boundary v2: `2026-08-20T16:57:00Z`;
- backup:
  `/opt/weather-hunt/backups/missed-opportunity-projection-v1-20260820T1635Z`;
- rollback:
  1. остановить только `weather-missed-opportunity-shadow.timer`;
  2. вернуть code/unit/state/latest из backup;
  3. вернуть sealed ledger на прежний `ledger.jsonl` path;
  4. удалить из unit только `--projection` и вернуть `MemoryMax=192M`;
  5. daemon-reload и isolated canary;
  6. owner/positions не откатывать.

## Значение для входов и прибыли

- количество canonical paper-входов: без изменений;
- выбор корзины: без изменений;
- исполнение и sizing: без изменений;
- TP и official close: без изменений;
- доказательство прибыли: стало надёжнее технически, потому что research cases
  снова догоняются и не исчезают за timeout, но сама прибыль не доказана.
