# Post-Peak Topology Ownership Repair V1 — 2026-08-26

## Итог

Статус: `PROVEN`.

Граница установки:
`POST_PEAK_TOPOLOGY_OWNERSHIP_V1_20260826T145000Z`.

## Причина RED

`weather-post-peak-upper-no-timing-price-v1.service` причинно читал журнал
`airport_degree_transition_shadow_v1`, но topology-аудит ошибочно считал
входной аргумент `--journal-dir` writable target. Одновременно этот активный
observer и `weather-source-lead-causal-model-v1.service` не имели
зарегистрированной роли в topology-классификаторе. Результат: ложный shared
writer, две BROKEN строки и красный `weather-hunt-healthcheck.service`.

## Ремонт

- активная server-версия post-peak observer и его systemd units возвращены в Git;
- входной airport journal явно классифицирован как read-only для этого observer;
- собственные `state/latest/latest.md` остались единственными writable outputs;
- post-peak и source-lead causal-model зарегистрированы как отдельные observers;
- script, units, canonical entrypoint и runtime identity hashes зарегистрированы;
- модель, Transition V2, sizing, TP, owners, позиции и PnL не менялись.

## Доказательство после установки

- topology: `119/119 PROVEN`;
- canonical entrypoints: `128 matched / 0 unregistered / 0 mismatch`;
- shared write targets: `0`;
- runtime identity: `282/282 PROVEN`;
- `systemctl --failed`: `0`;
- healthcheck, evidence health и post-peak service: exit `0/SUCCESS`;
- paper evidence health: `NEEDS_EVIDENCE`, BROKEN invariants `0`;
- paper state SHA256 до/после:
  `44800790f8b6b9f031bce3a882a5526665444e43718a8823c1a0d1fe2d12caea`;
- owners/positions: `48/48`, new entries `0`, live-order mutations `0`.

Post-peak shadow на canary сохранил `50` независимых cases, `7` confirmed,
`27` cases с причинно исполнимой pre-confirmation котировкой и `0` settlement.
Это forward evidence интересного окна, но не доказательство прибыли.

## Тесты и безопасность

- профильные: `58 passed`;
- полный suite: `6252 passed, 29 skipped, 180 subtests passed`;
- backup:
  `/opt/weather-hunt/backups/post-peak-topology-repair-v1-20260826T145000Z`;
- live, orders, risk и Telegram не менялись и остаются выключенными.
