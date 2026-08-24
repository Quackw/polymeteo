# Server68 orphan atomic tempfiles cleanup — Dale Proof (2026-08-21)

## Простой итог

Дисковое предупреждение создавали не только сегодняшние активные журналы, а
89 старых `.state.json.<pid>.tmp` оркестратора общим размером 3.27 ГБ. Они
появились до границы cache compaction `2026-08-21T06:05Z`; после неё новые
orphan-файлы не накапливаются. Файлы побайтно заархивированы и удалены из hot
directory только после проверки SHA-256 и восстановления.

Verdict: **PROVEN**.

## PROVEN

- Runtime orientation: Server68, `/opt/weather-hunt/new-chat`, state root
  `/opt/weather-hunt/state/server68`.
- Selection: только файлы, совпавшие с
  `^\.state\.json\.\d+\.tmp$`, имевшие mtime до `06:05Z` и не открытые ни
  одним процессом.
- Candidates: `89`, source bytes `3,272,365,704`.
- Archive:
  `/opt/weather-hunt/backups/orphan-atomic-tempfiles-v1-20260821T1130Z/orphan_state_tempfiles.tar.gz`.
- Archive bytes: `171,479,743`; saved bytes: `3,100,885,961`.
- Archive SHA-256:
  `44887c4dcb6363c6e667f050e56be25f33e63be8bfc7b164b3b8d95121cd74dd`.
- Two-file canary archived and removed copies, then restored both with their
  original SHA-256.
- A member of the production archive was independently restored and matched
  its manifest SHA-256.
- Disk changed from `84% / 13G free` to `81% / 16G free`.
- Deadman recovery cycle at `2026-08-21T11:36:27Z`: `status=PROVEN`,
  `failure_signature=null`, local recovery only.
- Active transient atomic temp files still appear during a write and disappear
  normally; no post-boundary orphan accumulation was observed.

## Runtime safety

- Active positions `108`; closed `463`; new actions `0`.
- Cash `$29.45596478`; realized paper PnL `-$2.60676522`.
- Runtime identity manifest unchanged:
  `84da0ce21ffe33e404dcb83596840b334408353156ca0d6b3fc6a14d7258e5a8`.
- `paper_only=true`, `decision_influence=false`, `orders_sent=false`,
  `live_changed=false`, `risk_changed=false`, `telegram_sent=false`.
- Active daily journals, model, bucket, sizing, owner, replacement, TP, cohort
  and PnL accounting were not changed.

## Rollback

Manifest, verified archive, exact one-time archiver and boundary capsule live in
`/opt/weather-hunt/backups/orphan-atomic-tempfiles-v1-20260821T1130Z`.
Restore first into a separate directory:

```text
tar -xzf orphan_state_tempfiles.tar.gz -C RESTORE_DIRECTORY files/
```

These were abandoned temporary atomic-write copies, not canonical state. Do not
restore them into the live directory without a separate consumer justification.

## Remaining boundary

The current-day ladder journals remain large by design and were not segmented.
Deadman projection is now healthy, but disk growth should continue to be
observed. A new active-journal format would be a separate architecture change,
not part of this cleanup.
