# Canonical Ledger Batch Guard v1 — Dale Proof

Дата: 2026-08-24  
Boundary: `CANONICAL_LEDGER_BATCH_GUARD_V1_20260824T130359Z`

## Простой итог

Причина редкого timeout была не в размере журнала и не в торговой модели.
Один и тот же многомегабайтный owner/edge input хешировался по два раза для
каждой из 33 карточек. Под системным лимитом `CPUQuota=10%` это растягивало
обычный цикл до 80–90 секунд и один раз упёрлось в неизменённый timeout 90
секунд.

Ремонт сохраняет тот же immutable guard, но выполняет его один раз до всей
пачки и один раз после неё. Внутри уже защищённой пачки повторное хеширование
на каждой карточке отключено. Default standalone adapter guard остаётся
включённым.

## PROVEN

- До ремонта текущие 33 карточки строились за `2.982s` CPU/wall на локальном
  контрольном replay; после ремонта — за `0.193s`.
- Проекции до/после имеют одинаковый SHA256:
  `6f97a0848db71fc6a05b5aedb6ad8a9ab47ee38712d7084b96fa2d18cccee395`.
- Regression tests доказывают два digest на пачку и обнаружение намеренной
  мутации адаптером.
- Targeted: `20 passed`; полный suite: `6096 passed`, `29 skipped`,
  `180 subtests`, failures `0`.
- Server68 hashes после установки совпадают с Git/manifest; runtime identity
  `222/222 PROVEN`.
- Два последовательных серверных canary: `13:10:28Z → 13:10:39Z` и
  `13:15:20Z → 13:15:31Z`, оба `Result=success`, CPU `1.093s/1.095s`.
  Второй штатный path/timer-cycle принял одно настоящее новое evidence event:
  `814 → 815`, `event_count=3132`. Systemd `CPUQuota=10%` и
  `TimeoutStartSec=90` не менялись.
- Backup:
  `/opt/weather-hunt/backups/canonical-ledger-batch-guard-v1-20260824T130359Z/`.
- Финальная health-проверка сформирована естественно в
  `2026-08-24T13:19:18Z`: `23 PROVEN`, `14 NO_EVIDENCE`, `0 BROKEN`;
  `systemctl --failed` пуст. Server68: disk `71%`, RAM available около
  `3.0 GiB`, swap `61 MiB/2 GiB`.

## PARTIAL

- Эта техническая health boundary не засчитывается в торговую natural
  acceptance `2/2` по новым reached station-day.

## NO_EVIDENCE

- Ремонт не создаёт доказательства прибыльности и не меняет число paper-входов.
- Новых независимых reached station-day для Transition V2 acceptance после
  этой технической boundary пока не заявлено.

## CONTRADICTED

- Нет свежего доказательства, что требовалось повышать CPU quota, timeout или
  ослаблять validator. Измерения указывают на повторную сериализацию как точную
  причину.

## Safety / rollback

Formula, FULL/SIMPLIFIED, bucket, thresholds, sizing, TP, owner, positions,
cohort и PnL не менялись. Live trading, orders, risk и Telegram выключены.
Rollback: восстановить два Python-файла и два runtime manifest из узкого backup;
unit/drop-in не менялись.

## Verdict

`PROVEN` для устранения повторного batch hashing и двух серверных canary.
