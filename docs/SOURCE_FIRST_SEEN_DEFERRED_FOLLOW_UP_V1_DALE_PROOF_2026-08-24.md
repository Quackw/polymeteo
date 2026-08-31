# Source First-Seen Deferred Follow-Up V1 — Dale Proof

## Простой итог

Оставшаяся задержка была не в погодной модели и не в Transition V2. Повторная
проверка source-first claim запускалась внутри ещё завершающейся systemd-
транзакции ladder. Поэтому systemd мог принять команду, но не поставить новый
проход: claim сохранялся и ждал обычный таймер.

На Server68 установлен отдельный отложенный мост. После успешного ladder он
ждёт одну секунду, затем запускает существующий fail-closed gate. Если точного
pending claim нет, gate пропускается. Если claim всё ещё актуален и canonical
high-water отстаёт, запускается существующий ladder. Новый сборщик, writer,
экономический owner или торговый путь не создавались.

## Root cause

- Прямой `OnSuccess=weather-source-first-seen-reached-trigger-v1.service`
  выполнялся внутри completion transaction исходного ladder.
- Повторный `systemctl start weather-temperature-ladder-books.service` мог
  оставаться no-op, пока исходная oneshot-служба ещё деактивировалась.
- На естественном `UUWW 18→19°C` это дало `first_seen→edge=366.059s`, то есть
  превышение цели на `66.059s`.

## Repair

- `85-source-first-seen-follow-up.conf` теперь вызывает отдельный
  `weather-source-first-seen-follow-up-v1.service`.
- Новый oneshot-мост имеет `After=weather-temperature-ladder-books.service`,
  задержку одну секунду и вызывает только существующий строгий gate.
- Installed SHA-256 drop-in:
  `8aee37d82a6c294f5ac0fbdd51bb9b1fabd030a5b807b295011aa107273d0750`.
- Installed SHA-256 service:
  `c78047d93b12fec3396141ccde7953e79bdd508d33cb1c99a56b97c7ec5e4b96`.
- Boundary:
  `SOURCE_FIRST_SEEN_DEFERRED_FOLLOW_UP_V1_20260824T120454Z` at
  `2026-08-24T12:04:54.090375+00:00`.

## Fresh verification

- `systemd-analyze verify` on Server68: clean.
- No-pending canary: deferred bridge completed; strict gate saw no candidates;
  ladder did not receive an extra run.
- Natural LTFM observation `27→28°C` was first seen at `12:04:39Z`, fifteen
  seconds before the new boundary. The first gate claimed it at `12:07:10Z`
  while a ladder generation was already active. At `12:08:10Z` the unchanged
  claim was classified `pending_exact_claim_retry`; after the ladder completed,
  the deferred bridge rechecked it, and canonical high-water became `28°C`.
- This proves the formerly missing scheduling transition. It does not count
  toward forward `2/2`, because its first-seen clock precedes the boundary.
- Fresh paper evidence health after installation reports runtime topology
  `PROVEN 110/110`, runtime code identity `PROVEN 215/215`, storage `69.139%`
  used, and no failed systemd units.

## Tests

- Targeted scope: `29 passed`.
- Full suite: `6091 passed, 29 skipped, 180 subtests passed`.
- `git diff --check`: clean.

## Dale Proof capsule

claim: remove the remaining scheduling race and obtain two independent natural
station-days with `source first seen → exact causal book + Transition
evaluation <= 300s`.

verified scope: local implementation/tests and Server68 runtime after boundary
`SOURCE_FIRST_SEEN_DEFERRED_FOLLOW_UP_V1_20260824T120454Z`.

verdict: PARTIAL

atomic claims:

- exact root cause in the systemd completion transaction — PROVEN;
- deferred fail-closed recheck installed and identity-verified — PROVEN;
- no-pending path does not create an extra ladder generation — PROVEN;
- pending exact claim is retried after the active generation — PROVEN on LTFM;
- two new independent post-boundary natural cases within five minutes —
  UNPROVEN, strict score `0/2` at the time of this report;
- model and trading state unchanged — PROVEN by contract, tests and runtime
  safety fields.

contradictions: none for the narrow scheduling repair. The required natural
acceptance sample is incomplete.

coverage boundary: LTFM is useful direct runtime evidence for the mechanism,
but is excluded from `2/2` because `source_first_seen_at_utc` is fifteen seconds
before the activation boundary.

## Backup / rollback

Backup:
`/opt/weather-hunt/backups/source-first-seen-deferred-follow-up-v1-20260824T1205Z/etc-systemd`.

Rollback restores only the previous `85-source-first-seen-follow-up.conf`,
removes/disables the new static bridge unit if required, and runs
`systemctl daemon-reload`. No state, model or portfolio rollback is needed.

## Safety

Formula, FULL/SIMPLIFIED, bucket selection, thresholds, sizing, TP, owner,
positions, cohort and PnL were not changed. Live trading, orders, risk and
Telegram remain off. A paper activation boundary is not authorized before the
strict natural score reaches `2/2`.
