# Source Trigger Pre-Ladder Causal Carry V1 — Dale Proof

## Простой итог

Свежий переход больше не должен исчезать из-за порядка двух штатных стадий.
До запуска тяжёлой карточки trigger сохраняет полную неизменяемую квитанцию:
станцию, локальную дату, source observation id, observed/first-seen clock,
предыдущий canonical high-water и новый source high-water. Post-ladder bridge
может восстановить переход только при точном совпадении всех этих полей с
новым weather generation. Любое несовпадение остаётся `OBSERVATION_ONLY`.

Торгового влияния нет. Формула, FULL/SIMPLIFIED, bucket, sizing, owner,
replacement, TP, позиции, cohort и PnL не менялись.

## Root cause

На свежем `UUWW | 2026-08-24 | 14→15°C` trigger увидел доказанный новый
максимум и запустил canonical ladder. Ladder первым обновил high-water до
15°C. Bridge, выполнявшийся после него, увидел `previous=15 / retained=15` и
выдал `station_max_did_not_advance`; atomic request и downstream edge не были
созданы. Это ordering defect между scheduler и bridge, а не ошибка погоды,
корзины или фильтра.

## Repair

- `work/check_source_first_seen_reached_trigger_v1.py` пишет claim-state v2 с
  полным pre-ladder causal comparison.
- `work/bridge_station_max_jump_source_v1.py` читает claim-state только когда
  post-ladder evidence уже стало равным retained high-water.
- Принимается только exact
  `station + local_date + source_observation_id + temperature + clocks`.
- Проверяется порядок часов:
  `observed <= first_seen <= claimed <= weather capture`.
- Цена, token, bucket или поздний book не ищутся и не восстанавливаются.
- Старые v1 claims LTFM/UUWW не повышены задним числом.

## Dale Proof capsule

claim: health/manifest и архивирование восстановлены; доказанный reached не
теряется между trigger и bridge; два новых station-day проходят полный путь не
более чем за пять минут.

verified scope: локальная реализация и negative controls; установленная
Server68 identity; текущий archive/runtime health на 2026-08-24 05:55Z.

target: Server68 `/opt/weather-hunt/new-chat`, boundary
`SOURCE_TRIGGER_PRE_LADDER_CAUSAL_CARRY_V1_20260824T054900Z`.

verdict: PARTIAL

atomic claims:

- manifest/code identity восстановлены — PROVEN — topology `119/119`, runtime
  code identity `215/215`.
- verified archive продолжает работать — PROVEN — timer active, последний
  service result success, retry/outbox ранее `0`; disk сейчас `79%`, около
  `17 GiB` свободно.
- pre-ladder transition переносится только по exact identity — PROVEN —
  positive reproduction и mismatch/late-clock negative tests.
- модель и trading state не изменены — PROVEN — оба файла имеют
  `decision_influence=false`; live/orders/risk/Telegram остаются off.
- два новых независимых station-day дают полный путь `<=5m` — UNPROVEN — после
  boundary естественных событий ещё нет, счёт `0/2`.

primary signal: targeted causal-chain suite `52 passed`; deployed source
SHA-256 совпал с frozen Server68 manifests, code identity `215/215 PROVEN`.

supporting evidence: full suite `6086 passed, 29 skipped, 180 subtests`; один
старый local dirty-package hash-closure failure не относится к двум изменённым
файлам и не скрывался. Server174 executor active, process swap `0`.

contradictions: full natural acceptance ещё отсутствует; disk deadman остаётся
warning из-за нижней оценки `~89.4%` к UTC-midnight, хотя текущая ёмкость ниже
warning threshold.

checks not passed: natural forward `0/2`; общий Dale verdict не может быть
`PROVEN` до двух новых событий.

coverage boundary: LTFM и UUWW до boundary диагностические и в forward 2/2 не
засчитываются.

next decisive check: первый новый exact source high-water после boundary должен
создать claim v2, atomic request, Transition evaluation и causal book в пределах
пяти минут; затем то же для второго независимого station-day.

## Backup / rollback

Backup Server68:
`/opt/weather-hunt/backups/source-trigger-causal-carry-v1-20260824T0549Z`.

Rollback: восстановить два Python-файла из backup и согласованные frozen
manifests. Claim-state v2 можно оставить: старый код использует только identity
поля и не получает торговых полномочий.
