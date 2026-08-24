# Server68 health/manifest and atomic source repair v1 — Dale Proof

## Простой итог

Четыре причинных пакета не были плохими погодными сигналами. Активный
Server68 runtime строил atomic-card старой версией
`core/atomic_probability_passport.py`: в поле достигнутого максимума попадала
текущая температура. Строгий validator правильно оставлял такие пакеты в
`NO_EVIDENCE`.

Установлена только уже протестированная версия builder, которая берёт
`market_reference_max_c` того же station/date/generation. Validator, bucket,
forecast и торговые разрешения не ослаблялись.

## PROVEN

- До ремонта четыре pending-пакета имели reason
  `atomic_weather_does_not_include_trigger_max`.
- После ремонта:
  - `EGLC 22°C` — `PROVEN`;
  - `KBKF 82°F` — `PROVEN`;
  - `KBKF 83°F` — `PROVEN`;
  - следующий `KBKF 84°F` — `PROVEN`;
  - ранее ожидавшийся `KMIA 92°F` также стал `PROVEN`, когда источник достиг
    trigger.
- Очередь после закрытия: `pending_request_count=0`.
- Второй natural canary принял ещё четыре новых события (`KMIA 93°F`,
  `KBKF 87°F`, `KATL 86°F`, `KORD 76°F`) без ослабления validator.
- Runtime code identity: `190/190 PROVEN`.
- Canonical entrypoints: `116 matched`, `0 hash mismatch`, `0 unregistered`.
- Падения systemd после восстановления: `0`.
- Transition V2 продолжил только shadow-наблюдение: `45` paired scored receipts,
  `90` probability outputs; `paper_entry_allowed=false`,
  `owner_creation_allowed=false`, `decision_influence=false`.
- Targeted suite: `145 passed`.
- Full suite: `5925 passed, 29 skipped, 180 subtests passed`.

## PARTIAL

- Runtime topology больше не `BROKEN`, но остаётся `NO_EVIDENCE`: три
  инфраструктурные роли ещё не имеют полного доказательства, а старые OOM
  события присутствуют в 24-hour окне.
- `PAPER_EVIDENCE_HEALTH` свежий, но общий результат `NEEDS_EVIDENCE`, потому
  что остаются исследовательские пробелы и предупреждение по диску.
- Диск остаётся на `84%`; это не результат данного ремонта и требует
  отдельного наблюдения/ротации, а не изменения модели.

## UNPROVEN

- Прибыльность FULL_CONTROL или SIMPLIFIED_SHADOW не доказана: новых official
  outcomes недостаточно.
- Ни одна вероятность не получила экономических полномочий.

## Safety

- Backup:
  `/opt/weather-hunt/backups/health-atomic-repair-20260821T1710Z`.
- Technical boundary:
  `server68-health-manifest-atomic-source-repair-v1-20260821T171128Z`.
- Не менялись formula, remaining heat, exact-next, bucket, sizing, owner,
  replacement, TP, cohort и PnL accounting.
- Live trading, real orders, production risk и Telegram выключены.

## Rollback

Восстановить из backup прежний `core/atomic_probability_passport.py` и два
runtime manifest. Runtime state/journals назад не откатывать: новые immutable
PROVEN evidence bundles являются естественными наблюдениями и не должны быть
перезаписаны.

