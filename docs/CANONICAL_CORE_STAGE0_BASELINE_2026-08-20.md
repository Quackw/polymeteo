# Polymeteo Canonical Core — Stage 0 baseline/freeze

Дата сверки: 2026-08-20 UTC.

## Простой итог

Каноническая paper-линия уже существовала до этого этапа: authority-first proposal board → single owner lifecycle v2 → product read model. Формула прогрева, remaining heat, exact-next selector, выбор корзины, sizing и TP25/50/90 заморожены. Live trading, реальные заявки, risk и Telegram выключены.

Stage 0 обнаружил один технический P0-разрыв: causal transaction orchestrator повторно читал уже terminal-наблюдения и трижды был убит по памяти после предыдущего hot-state ремонта. Исправление не добавило торговых причин отказа: terminal ID исключаются из повторного чтения, pending ID сохраняются; измеренный лимит памяти поднят со 160M до 192M.

## Git и рабочие деревья

- Каноническое рабочее дерево ремонта: `/private/tmp/polymeteo-foundational-owner-repairs`.
- Ветка: `codex/foundational-owner-repairs`.
- Исходный HEAD Stage 0: `5d99b26d532e79214b6bc1af3e62987d4ac0d6dd`.
- Чужие dirty-артефакты сохранены и не включались в ремонты: реестр screenshot cases и четыре control-case Markdown файла.
- Делегированное worktree `bf2b` было detached на `18951cbb` и также осталось нетронутым.

## Runtime identity

- Server68: `68.183.9.4`.
- Канонический runtime: `/opt/weather-hunt/new-chat` → `/opt/weather-hunt/releases/20260817T2022Z`.
- `verify_runtime_orientation.py --surface daily_pnl`: OK.
- `verify_runtime_orientation.py --target server68`: OK.
- После регистрации Stage 1 code identity: `PROVEN 374/374`.
- Topology остаётся `NO_EVIDENCE`, а не `PROVEN`, только из-за 24-часового окна старых OOM и resource warnings; canonical hash mismatch = 0, not registered = 0, failed last run = 0.

## Границы активации до Stage 1

- Single Owner Lifecycle v2: `2026-08-19T17:03:14.236757+00:00`.
- Proposal board: `2026-08-20T05:56:46.757058+00:00`.
- P0 causal hot-path repair: `2026-08-20T07:10:52Z`.

## Позиции и economic owner на baseline

Single Owner Lifecycle v2 был единственным canonical economic owner.

- 18 owner receipts.
- 9 позиций: 5 OPEN, 4 CLOSED_OFFICIAL.
- Открыты: EFHK 17 YES, KSFO 68 YES, OEJN 35 YES, WMKK 35 YES, WSSS 34 YES.
- Official closed: KATL, KDAL, KLGA, SAEZ.
- Replacements: 0.
- Duplicate/opposite owner attempts: 0.
- Correct candidate blocked by owner: 0.

Финансовые линии на baseline не смешивались:

- official settlement: `-5.372026585... USD`, 4 независимых official closes;
- realized paper TP: `+0.4252625 USD`;
- open mark: `NO_EVIDENCE`, потому что bid book stale;
- combined cross-strategy PnL: запрещён и равен null.

## Состояния proposal board

Всего 9 карточек:

- 5 `OWNER_PROPOSAL_READY`;
- 2 `WAITING_SETTLEMENT_AUTHORITY`;
- 2 `EXPIRED_SETTLEMENT_AUTHORITY`.

Owner rejection reasons на baseline:

- `after_cost_edge_below_policy`: 1;
- `alternative_proposal_not_selected`: 1;
- pre-owner-boundary: 6.

Stage 0 не менял ни одну из этих причин.

## Ресурсы

До ремонта:

- RAM: 3.8 GiB, доступно около 2.7 GiB;
- swap: 85 MiB / 2 GiB;
- disk: 73%, свободно 21 GiB.

После P0 и Stage 1:

- RAM доступно около 3.0 GiB;
- swap: около 68 MiB / 2 GiB;
- disk: 74%, свободно 21 GiB;
- causal штатный peak после ремонта: 145.4 MiB и затем ниже, swap peak 0;
- новых kernel OOM после P0 boundary не найдено.

## Тестовый baseline и replay scope

- Исходный полный suite: `6158 passed, 29 skipped, 180 subtests`.
- После P0: targeted `60 passed`.
- После полной реализации Edge Receipt: `6171 passed, 29 skipped, 180 subtests`.

Контрольный scope закрепляет:

- entry;
- weather/authority rejection;
- minimum 5 shares;
- adaptive sizing;
- replacement;
- TP с bid depth;
- official close;
- no-signal control;
- конфликт двух labs;
- receipt error при продолжающемся paper lifecycle.

## Backup и rollback

- Общий Stage 0 backup: `/opt/weather-hunt/backups/canonical-core-stage0-20260820T070655Z`.
- P0 backup: `/opt/weather-hunt/backups/causal-hotpath-p0-20260820T071052Z`.
- P0 rollback: остановить только causal path/timer/service, вернуть script/service/state из P0 backup, выполнить daemon-reload, затем запустить только causal service/path/timer.

## Freeze

Во время Stage 0 не менялись:

- heating formula;
- remaining heat;
- exact-next selector;
- bucket criteria;
- settlement authority;
- sizing;
- TP25/50/90;
- owner;
- live/orders/risk/Telegram.

Следующий разрешённый этап после этого baseline — только пассивный Edge Receipt v1.
