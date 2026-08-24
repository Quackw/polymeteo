# Source First-Seen Follow-Up V1 — Dale Proof

## Простой итог

Server68 стабилизирован по диску, а доказанный source-first claim больше не
остаётся ждать следующего пятиминутного таймера, если первый `systemctl start`
пришёл во время уже работающего ladder. После завершения ladder тот же
неизменяемый claim проверяется штатным gate ещё раз.

Ремонт не меняет погоду, вероятность, корзину, размер, TP, owner, позиции,
cohort или PnL. Он не создаёт бумажных или реальных сделок.

## Root cause

`weather-source-first-seen-reached-trigger-v1.service` использует
`systemctl --no-block start weather-temperature-ladder-books.service`. Если
ladder уже active, systemd корректно принимает команду как no-op. Claim
сохранялся и оставался pending, но повторная проверка происходила только после
следующего executor pull/timer generation. Поэтому свежий достигнутый максимум
мог ждать несколько минут до canonical weather generation.

## Repair

- Добавлен systemd drop-in
  `deploy/systemd/weather-temperature-ladder-books.service.d/85-source-first-seen-follow-up.conf`.
- После успешного ladder запускается существующий source-first gate.
- Gate fail-closed: при отсутствии pending exact claim он завершается через
  `ExecCondition` и не запускает новый ladder.
- Если claim всё ещё pending, запускается ровно один следующий штатный ladder;
  параллельного collector, нового writer или нового экономического owner нет.
- Installed SHA-256:
  `43d0939770fb6ba117ed91f70117ba139a4d9d05388e1e48c74013ea98b47185`.
- Boundary:
  `SOURCE_FIRST_SEEN_FOLLOW_UP_V1_20260824T110211Z` at
  `2026-08-24T11:02:11.685485+00:00`.

## Server68 storage recovery

- 82 closed-day gzip artifacts, 11,394,964,075 bytes, were copied to
  Server174 under
  `/opt/polymeteo_cold_archive/server68/snapshots/20260824T1045Z/payload`.
- Exact manifest SHA-256:
  `7b4100614a2c70ba1d767b427eda4be0cb181f7d89b17661c4fa5394565d52f8`.
- Server174 rehashed all 82 files successfully before any source deletion.
- Server68 pruning dry-run and apply each independently rehashed all 82 exact
  source paths before unlinking them.
- Disk changed from about 82–83% used / 14 GiB free to 69% used / 24 GiB free.
- Restore source is the verified Server174 snapshot above. The off-host receipt
  is also catalogued on Server68 under
  `/opt/weather-hunt/state/server68/archive/offhost_catalog/server174/20260824T1045Z/`.

## Natural forward check

First post-boundary case:

- `UUWW | 2026-08-24 | 18→19°C`;
- source first seen `11:16:07Z`;
- canonical weather snapshot `11:20:36Z`;
- exact atomic causal book received `11:21:56.990119Z`;
- Transition evaluation/edge recorded `11:22:13.059345Z`;
- exact adapter reason `ATOMIC_CAUSAL_BOOK_EXACT_MATCH`;
- `transition → ready`: 97.059 s;
- `first seen → ready`: 366.059 s.

The event proves that the pending claim is not lost and the exact saved book
reaches downstream. It does **not** pass the strict `<=300 s` end-to-end goal.
It is therefore a failed acceptance observation, not Canary 1.

## Dale Proof capsule

claim: stabilize Server68 and obtain two independent natural station-days with
`source first seen → exact causal book + Transition evaluation <= 5 min`.

verified scope: Server68 runtime, Server174 cold archive, local implementation,
tests and first natural post-boundary case on 2026-08-24.

target: Server68 `/opt/weather-hunt/new-chat`, boundary
`SOURCE_FIRST_SEEN_FOLLOW_UP_V1_20260824T110211Z`.

verdict: PARTIAL

atomic claims:

- verified cold archive and recoverable disk cleanup — PROVEN;
- runtime topology/code identity and infrastructure deadman healthy — PROVEN;
- pending active-generation claim receives a post-ladder retry — PROVEN;
- exact causal book reaches Transition without price fallback — PROVEN on UUWW;
- two independent natural cases within five minutes — UNPROVEN, score `0/2`;
- trading state/model unchanged — PROVEN by contract/tests and runtime safety.

primary signal: UUWW latency journal reports
`ATOMIC_CAUSAL_BOOK_EXACT_MATCH`, complete clocks and 366.059 seconds from
first receipt to evaluation.

supporting evidence: targeted suite `21 passed`; full suite `6091 passed,
29 skipped, 180 subtests passed`; `systemd-analyze verify` clean; Server68
deadman `PROVEN`, alert closed, consecutive successes 4.

contradictions: the first natural case exceeded the goal by 66.059 seconds.

checks not passed: natural forward acceptance `0/2`; paper activation boundary
must not be opened yet.

coverage boundary: earlier events and technical canaries do not count toward
the natural `2/2`.

next decisive check: reduce or eliminate the remaining
`first-seen → canonical weather snapshot` wait without creating a parallel
collector, then obtain two new independent station-days under a separate
technical boundary.

## Backup / rollback

Server68 backup:
`/opt/weather-hunt/backups/source-first-seen-follow-up-v1-20260824T110145Z`.

Rollback: remove/restore only the `85-source-first-seen-follow-up.conf`
drop-in from that backup and run `systemctl daemon-reload`. The verified cold
archive is restored from Server174 using the frozen manifest; no broad restore
or Git reset is required.
