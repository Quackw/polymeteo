# Transition V2 multi-station paper activation v1

## Простой итог

Отдельной новой границей снят только глобальный лимит одной natural
paper-позиции. Теперь каждая новая полностью доказанная карточка другого
`station + local_date` может получить собственного `FULL_CONTROL` paper-owner.
Один station-day по-прежнему не может получить второго владельца.

Это не включение live и не доказательство прибыли. Первая позиция LLBG
доказала owner/fill/изоляцию, но её mark, TP и официальный итог ещё
отсутствуют и остаются отдельным незакрытым lifecycle-доказательством.

## Activation boundary

- contract: `TRANSITION_V2_NATURAL_PAPER_MULTI_V1_20260824T171500Z`;
- status: `ACTIVE_MULTI_STATION_DAY`;
- activated at: `2026-08-24T17:15:00Z`;
- global position cap: отсутствует;
- portfolio mode: `INDEPENDENT_STATION_DAY`;
- single proof:
  `TRANSITION_V2_SINGLE_OWNER_PROOF_V1_LLBG_20260824T154152Z`.

До этой границы все уже обработанные карточки остаются baseline/rejected и
назад не переигрываются.

## Что доказано первой естественной позицией

- `LLBG | 2026-08-24` получил ровно одного owner и одну position;
- generation/token/book hash совпали;
- FULL_CONTROL был единственным экономическим решением;
- SIMPLIFIED_SHADOW economic influence = false;
- другие station-day не получили мутаций от LLBG;
- live order mutations = 0.

Отдельно и честно:

- natural lifecycle: `PARTIAL`;
- strategy profit: `NO_EVIDENCE`.

## Tests и runtime

- targeted: `28 passed`;
- full: `6122 passed`, `29 skipped`, `180 subtests`, failures `0`;
- topology: `111/111 PROVEN`, canonical entrypoints `120/120`;
- runtime identity: `231/231 PROVEN`;
- failed units: `0` после устранения deployment omission source-копии unit;
- Server68: disk `73%`, available RAM `3182 MiB`, swap `60/2047 MiB`;
- initial multi canary: owner/position `1/1`, new entries `0`, live mutations
  `0`;
- first post-boundary natural card: `KDAL | 2026-08-24`, reached `101°F` →
  exact-next `YES102°F`, executable ask/VWAP `1.9¢`, `52.63157895` shares,
  gross `$1.00`, fee `$0.04905`, total `$1.04905`;
- KDAL exact identity: generation
  `99b45e2e-d97c-4833-bd7b-a716f3b35319`, token
  `507988...835525`, book hash `70e91b...baec9`;
- second post-boundary natural card: `KSEA | 2026-08-24`, causal ask/VWAP
  `0.1¢`, `1000` shares, gross `$1.00`, fee `$0.04995`, total `$1.04995`;
  generation `56adb6fc-17b8-48b7-8c40-4e97894d5f7e`, book hash
  `1e11ff...113ce`;
- final post-boundary state: owner/position `3/3` (`LLBG`, `KDAL`, `KSEA`),
  replay created no duplicate, live mutations `0`.

## Что намеренно не менялось

- FULL/SIMPLIFIED формулы и признаки;
- heating и exact-next selector;
- value threshold, fee, minimum size, sizing и TP;
- source identity и settlement logic;
- существующая LLBG position и ранее отклонённые cards;
- live, real orders, production risk и Telegram.

Системный source-authority conflict остаётся отдельным диагностическим хвостом
и не превращён в новый фильтр этой paper-когорты.

## Rollback

Backup:
`/opt/weather-hunt/backups/transition-v2-natural-paper-multi-v1-20260824T170800Z/`.

Rollback меняет только unit/contract обратно на single-canary, сохраняет
state/receipts для аудита и не удаляет уже созданные paper-позиции.

## Dale Proof

- multi contract/runtime activation: **PROVEN**;
- first natural owner proof: **PROVEN**;
- duplicate/station-day isolation: **PROVEN BY TEST**;
- identity/topology: **PROVEN**;
- zero live mutations: **PROVEN**;
- natural multi entry after boundary: **PROVEN**;
- independent station-day owners in runtime: **PROVEN (LLBG + KDAL + KSEA)**;
- natural lifecycle: **PARTIAL**;
- profit: **NO_EVIDENCE**.

Неизменяемая квитанция KDAL, созданная на самой границе, сохранила старое
название причины single-canary, хотя owner/position уже работали в multi-режиме.
Существующая квитанция не переписывалась. Будущие multi-входы используют
`MULTI_STATION_DAY_PAPER_FILLED`; эта правка только уточняет отчёт и не меняет
допуск входа или его экономику.
