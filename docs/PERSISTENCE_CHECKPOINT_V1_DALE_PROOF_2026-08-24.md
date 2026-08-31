# Persistence Checkpoint v1 — Dale Proof

Дата: 24 августа 2026 года

## Простой итог

Большой согласованный пакет Transition V2 больше не существует только как
незакоммиченный worktree. Код, тесты, конфигурации, systemd-контракты,
контрольные случаи и доказательные документы сохранены в Git commit
`db4afaa3b7f28b119e0db34de006d65156c3cd86`.

Это не меняет торговое решение, количество входов, выбор корзины, sizing, TP,
owner, позиции или PnL. Live trading, orders, risk и Telegram не включались.

## PROVEN

- Ветка: `codex/missed-ledger-projection-v1`.
- Исходная точка перед фиксацией:
  `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`.
- Контрольный commit пакета:
  `db4afaa3b7f28b119e0db34de006d65156c3cd86`.
- Зафиксировано `262` файла: `39152` добавленные строки и `399` удалённых.
- Runtime/generated roots остаются исключены через `.gitignore`; журналы,
  базы, outputs, archives и секреты в commit не добавлялись.
- До staging выполнен поиск явных private keys/API tokens; совпадений нет.
- Узкий критический scope после staging: `89 passed`.
- Полный suite: `6090 passed`, `29 skipped`, `180 subtests`, `1 failed`.
- Server68 сохраняет установленные последние ремонты:
  - `work/capture_temperature_ladder_books.py` →
    `e637549d77fbdb7d6b4c7ed69c190320911c23e2a0d06c54edf73157f794f65e`;
  - `work/check_source_first_seen_reached_trigger_v1.py` →
    `9183f8324f758a857680a11d9ffccf43562bce20862c69dec4461c0e4fb88008`.
- Основные observer timers Server68 active; Server174 executor active,
  restart count `0`.

## PARTIAL

Full suite не полностью зелёный. Единственный failure — runtime hash closure:
`11` локальных файлов уже отличаются от установленной Server68 версии, тогда
как оба manifest честно фиксируют именно активную серверную версию. Manifest
не переписан под локальные hashes и сервер не обновлялся этим checkpoint.

Это не потеря ремонта и не model failure. Это отдельная deployment boundary:
сначала нужно решить, должны ли эти `11` более новых локальных версий быть
установлены на Server68, затем backup/canary и только после этого обновить
runtime identity manifests.

## Rollback и восстановление

До staging созданы два локальных восстанавливаемых снимка:

- `/private/tmp/polymeteo-transition-v2-dirty-package-20260824T0740Z.tar.gz`
  (`sha256 8bb3b62a9b004aad2aeee2bdedcf5993815926a45fff68cabd9ac0012721cdf0`);
- `/private/tmp/polymeteo-transition-v2-tracked-20260824T0740Z.patch`
  (`sha256 7ded8ab670e751cc200433881d1512183b9a64561b98d90692d0915512f2cf7b`).

Git rollback должен выполняться новым revert commit, а не reset/checkout.
Server rollback последних ремонтов остаётся в ранее зафиксированных backup:

- `/opt/weather-hunt/backups/causal-clock-precision-v1-20260824T071601Z`;
- `/opt/weather-hunt/backups/pending-claim-reschedule-v1-20260824T072720Z`.

## Remote persistence

- Ветка `codex/missed-ledger-projection-v1` отправлена в `origin`.
- После push удалённая ветка содержала package commit и proof commit без
  расхождения с локальной историей.
- Создан полный проверенный Git bundle:
  `/private/tmp/polymeteo-transition-v2-persistence-20260824T0745Z.bundle`,
  sha256
  `00fbe1f6481a2cbb81cce16358ab672f6679d5b5b40e3fd501d55d8ee375caf9`.

## Verdict

`PROVEN` для сохранности исходного пакета: локальный Git, origin и полный
bundle содержат историю. Runtime identity остаётся отдельным `PARTIAL` gate
по `11` расхождениям и не замаскирован этим checkpoint.
