# Transition V2 Paired Shadow Observer — Dale Proof (2026-08-21)

## Простой итог

После общей research-boundary `2026-08-21T10:09:42Z` обе замороженные
модели впервые подключены к одним и тем же естественным reached-снимкам.
Observer только записывает сравнение. Он не создаёт paper-entry, owner,
position, sizing, TP, order, risk-решение или Telegram-сообщение.

Для входов, выходов и прибыли сейчас ничего не изменилось. Изменилось качество
доказательства: теперь результат `FULL_CONTROL` и `SIMPLIFIED_SHADOW` можно
сравнивать на общей причинной основе, а неполный пакет не исчезает молча.

## Что изменено

- Добавлен frozen history artifact
  `config/transition_trading_v2_frozen_history_profiles_v1.json`:
  503 суточных профиля / 45 станций, замороженных на той же границе, что и
  registry. Источник совпадает с registry по SHA-256
  `5ebf78b4...001b`; ни один history clock не достигает boundary.
- Добавлен `core/transition_shadow_observer_v1.py`: один immutable bundle даёт
  либо ровно две probability на одном `dataset_row_id`, либо один видимый
  `REJECTED` receipt.
- Добавлен append-only runtime writer
  `work/run_transition_shadow_observer_v1.py` с event-level idempotency и
  компактным `latest.json`.
- Установлен отдельный resource-bounded oneshot/timer:
  5 минут, `CPUQuota=25%`, `MemoryMax=256M`, `NoNewPrivileges=true`.

## Естественные canary

Источник: 22 immutable evidence bundles Server68 с mtime после registry
boundary. Причинное решение по-прежнему проверяет внутренний event clock;
mtime используется только для ограничения чтения старого архива.

- `14` bundles: `SCORED`;
- `28` probability outputs: ровно две на каждый scored bundle;
- `4`: `REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK`;
- `4`: `ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN`;
- повторный прогон: `22` duplicates, `0` новых journal rows;
- все scored receipts имеют роли
  `FULL_CONTROL + SIMPLIFIED_SHADOW` и один общий `dataset_row_id`.

Первое наблюдаемое расхождение пока только диагностическое:

- средняя calibrated P(next): FULL `0.779795`, SIMPLIFIED `0.793757`;
- средний абсолютный разрыв: `0.023134`;
- максимальный абсолютный разрыв: `0.045815` (FACT `21→22`).

Это не доказательство качества или прибыли: official outcomes этих новых
переходов ещё не присоединены.

## Tests

- observer/registry/adapter focused: `39 passed`;
- Transition/normalization targeted scope: `397 passed`;
- финальный полный repository suite:
  `5896 passed, 29 skipped, 180 subtests passed`;
- systemd observer tests: `9 passed`;
- `py_compile` и `git diff --check`: passed;
- server `systemd-analyze verify`: passed.

## Server/runtime

- Backup:
  `/opt/weather-hunt/backups/transition-v2-shadow-observer-v1-20260821T120000Z`.
- Boundary:
  `server68-transition-v2-shadow-observer-v1-20260821T115534Z`.
- Production journal:
  `/opt/weather-hunt/state/server68/outputs/transition_v2_shadow_observer_v1/journal.jsonl`.
- Timer: enabled/active, следующий запуск через пять минут.
- Canary runtime: около `3.0s`, peak RSS около `62 MB` без systemd quota;
  production unit ограничен `25% CPU / 256 MB`.
- Disk: `81%`, около `15 GB` свободно.

Paper portfolio до/после имеет одинаковый SHA-256
`cfd37372...ec13`:

- active: `108 → 108`;
- closed: `463 → 463`;
- realized paper PnL: `-$2.60676522 → -$2.60676522`.

## Dale Proof

### PROVEN

- Один естественный frozen snapshot создаёт две сравнимые shadow probability.
- 14/22 post-boundary bundles уже дали 14 пар / 28 outputs.
- 8 непригодных bundles получили точную видимую причину отказа.
- Повторный запуск не создаёт дубликаты.
- Frozen history, features и decision clocks не используют future labels.
- Observer не изменяет paper state и не имеет экономических permissions.
- Live, orders, risk и Telegram не включались.

### PARTIAL

- Forward collection работает, но пока охватывает только первые 14 пригодных
  переходов одного дня.
- Обе calibration остаются
  `CAUSAL_OOF_FITTED_FORWARD_UNVALIDATED` до независимых outcomes.

### NO_EVIDENCE / UNPROVEN

- Не доказано, что SIMPLIFIED лучше FULL или наоборот.
- Не доказано улучшение количества входов, TP или PnL.
- Не выбраны probability bands и экономическая activation не разрешена.

### CONTRADICTED

- Утверждение, что после boundary не было естественных пригодных снимков:
  противоречит 14 scored receipts.
- Утверждение, что observer влияет на действующую paper cohort:
  противоречит byte-identical portfolio state и запретам контракта.

## Rollback

1. `systemctl disable --now weather-transition-v2-shadow-observer-v1.timer`.
2. Архивировать отдельный observer output directory; не смешивать его с paper
   state.
3. По `target_inventory_before.json` все 12 targets до установки отсутствовали,
   поэтому rollback удаляет только перечисленные новые observer artifacts и
   units после отдельной проверки hashes.
4. `systemctl daemon-reload`.

Paper/runtime state восстанавливать не нужно: observer его не менял.

## Следующий безопасный пункт MASTER SPEC

Накопить official outcomes этих же immutable observations и сравнить FULL с
SIMPLIFIED на одинаковой forward cohort. До этого не менять bucket, heating,
sizing, owner, replacement, TP или PnL accounting и не давать probability
экономических полномочий.
