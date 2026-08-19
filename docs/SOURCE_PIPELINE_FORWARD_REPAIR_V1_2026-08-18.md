# Source Pipeline Forward Repair v1

## Цель

Устранить разрыв между быстрым погодным сигналом, settlement-authorized
максимумом и причинным paper lifecycle, не меняя формулу прогрева, выбор цены,
действующие когорты или защиту settlement identity.

## Граница

Ремонт является технической forward-only границей. Старые receipts, позиции,
PnL и official settlement не пересчитываются. Activation boundary создаётся
только при server68 canary.

## Контракт данных

Каждый station-day различает четыре независимых состояния:

1. `runtime_poll_status` — выполнился ли процесс опроса;
2. `weather_observation_status` — свежо ли фактическое наблюдение;
3. `settlement_authority_status` — доказана ли точная settlement-станция;
4. `fallback_status` — работают ли резервные API.

Ни одно из первых двух состояний не может подменять третье.

## Причинный WU scheduling

- decision-relevant station-days выбираются до фоновой ротации;
- лимит intraday settlement запросов повышается с 8 до доказанного bounded
  envelope 12;
- превышение приоритета остаётся явным `NO_EVIDENCE`, а не скрывается;
- WU receipt должен быть получен до paired ladder capture;
- scheduling не даёт monetary permission и не меняет weather facts.

## Settlement-authorized basket

Действующий `weather_architecture_repair_shadow_v1` остаётся владельцем
settlement-authorized receiver. При
`operational_only_source_controls_probability_surface=true` положительный
paper entry запрещён. Operational surface сохраняется только как диагностика.

## Повторный lifecycle

Действующий `generic_invalidated_target_reopen_v1` остаётся владельцем общего
reopen после `TARGET_REACHED` или `TARGET_INVALIDATED`. Старый leg неизменяем,
новый exact-next leg получает новую причинную identity и тот же station-day
economic risk.

## Что запрещено

- менять thermal/heating formula;
- выбирать корзину по дешёвой цене;
- ослаблять station/date/unit/token identity;
- backfill старых сделок или прибыли;
- складывать overlapping strategies;
- включать live trading, orders, risk, Telegram или auto-promotion.

## Dale Proof

До активации требуются targeted tests, полный локальный suite, совпадение
runtime identity, два последовательных server68 canary и свежие receipts после
activation boundary. Прибыльность остаётся `NO_EVIDENCE` до независимых
official закрытий.

## Server68 activation и canary

- Technical activation boundary: `2026-08-18T19:43:10+00:00`.
- Backup: `/opt/weather-hunt/backups/source-pipeline-forward-repair-20260818T194228Z/`.
- Два последовательных WU canary завершились `12/12`, failures `0`,
  priority targets `7`, priority overflow `0`; decision influence выключен.
- Новый read-only health observer после проверки clean-host bootstrap имеет
  service result `success`, exit `0`, restarts `0`; timer active+enabled.
- Он честно показывает `runtime_poll_status=HEALTHY`, но общий
  `status=DEGRADED`: резервные AVWX/CheckWX деградированы, 16 городов имеют
  stale/missing observation, а authority audit содержит 3 BROKEN verdicts.
  Это разделение видимости, не новая блокировка сделок.
- После canary RAM available около 2.8 GiB, root disk 78% (18 GiB free).
  Live, orders, risk, Telegram, formula и текущие когорты не менялись.

## Severity semantics hardening

- Общий `DEGRADED` заменён на независимые статусы `core_path_status`,
  `redundancy_status` и `decision_status`.
- Старый METAR теперь помечается `OBSERVATION_AGED`, а не ошибкой API.
  Неактивный optional source имеет `STANDBY`, а не ложный `HEALTHY`.
- Недоступный fallback не создаёт глобального блока. Глобальный
  `DECISION_BLOCKED_CORE_SOURCE` возможен только при отказе core source;
  settlement conflict остаётся локальным `AUTHORITY_QUARANTINES_PRESENT`.
- Финальный local suite: `6061 passed, 29 skipped, 0 failed, 180 subtests`.
- Два server68 passes: `CORE_HEALTHY_WITH_WARNINGS`, core `CORE_HEALTHY`,
  redundancy `REDUNDANCY_DEGRADED`, decision
  `AUTHORITY_QUARANTINES_PRESENT`; service success/exit 0/restarts 0.
- Runtime identity после deploy: `338/338 PROVEN`; failed units `0`.
  Backup: `/opt/weather-hunt/backups/source-health-severity-20260818T195521Z/`.

## 2026-08-19 — Shenzhen row quarantine and opposite-side admission guard

- Исторический ZGSZ19 payload доказал новый дефект: одна строка без `temp`
  делала весь exact-station receipt `NO_EVIDENCE`, хотя valid normalized rows
  `45035 / Lau Fau Shan` содержали35°C.
- Local forward repair отделяет fatal station/date/time/unit/identity reasons
  от row-level missing-temperature quarantine. Receipt остаётся `PROVEN` с
  явным `payload_quality_status=PROVEN_WITH_ROW_QUARANTINE`; malformed строка
  и её причина сохраняются, но не понижают monotonic high-water valid rows.
- Новый admission guard применяется только к будущим WU exact-NO token
  candidates: degraded exact receipt даёт
  `source_degraded_no_new_opposite_position`; reached exact bucket плюс все
  model Tmax ниже его нижней границы даёт
  `reached_bucket_conflicts_with_model_below_no`. Explicit modelled upper
  continuation не блокируется этим узким правилом.
- Blocked admissions сохраняются как `BLOCKED_PROPOSAL`, не создают paper
  position и исключены из accounting. Уже открытые historical positions не
  переписываются и не закрываются.
- Reconstructed Shenzhen19 replay доказал цепочку
  collector→monotonic35→paired book proof→blocked model-below NO35.
- Local proof после manifest freeze: полный repository suite `6104 passed, 29
  skipped, 0 failed`, `180 subtests passed`; control-case registry `119 cases`,
  `valid=true`.
- Это local code boundary. Server68 deploy/activation не выполнен; нужны
  backup, frozen identity match, два canary и свежий независимый receipt.
  Profitability остаётся `NO_EVIDENCE`.
