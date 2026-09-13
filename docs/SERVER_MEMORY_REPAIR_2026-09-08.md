# Server68: memory repair of two shadow jobs, 2026-09-08

Status: COMPLETE for this scoped repair. Installed 09:49:39 UTC; successful natural runs and updated cache verified at 09:55:14 UTC.
User authorization: reduce memory of official closeouts and operational edge shadow. No service quota increases, live/risk/orders/Telegram changes, source-scope changes, or broader cleanup.

## Root cause and scope

- Authoritative root: `/opt/weather-hunt/new-chat`, resolved release `/opt/weather-hunt/releases/20260907T1445Z_paper_stream_v1`.
- Official journal cache capped at 8,388,608 bytes. Existing cache 8,384,690 bytes / 1,765 rows; current latest 1,857 passports serialized compactly to 8,648,127 bytes, with 92 keys absent from cache. Cache identity no longer matched journal. Old checkpoint silently skips an envelope over 8 MiB, leading to repeated cold recovery.
- Operational edge loaded its entire roughly 44 MB card JSONL into a list. New reader retains only the latest eligible legacy card for each pending event, preserving first-on-tie and causal-card priority through the original selector.
- Official candidate writes bounded gzip checkpoints (8 MiB compressed, 32 MiB expanded), hashes JSON incrementally, frees rejected cache objects before cold recovery, reduces state inputs to station/day requests one file at a time, and streams HKO archive lines. Journal identity, code hash, payload checksum and row checks remain mandatory; corrupt caches fall back to journal.
- New cache path: `history_cache_v2.json.gz`; old cache retained for rollback. The full historical journal and finality rules are preserved.

## Local regression evidence

- 11 targeted old/new and cache-integrity tests pass, including >8 MiB payload, corrupt DEFLATE, truncated gzip, bounded expansion, journal mutation, Unicode line separators, tie handling and last-wins station requests.
- Existing closeout suite: original current server code 70 pass / 2 fail; candidate initially 70 pass / the same 2 fail. The two exact-summary assertions predate additional event-authority fields already in the server baseline. These failures are recorded, not hidden or counted as passes.
- A missing local dependency was read as one specific source file from server (`core/event_source_authority_v1.py`) and loaded only in test isolation. The local checkout is older than the active server release; candidates are based on exact saved server versions.

## Isolated server comparison

Only candidate source and probe code were uploaded. A bounded 11-file, 622,028,595-byte snapshot was copied **within server68**, including the full official journal. No working-data export. Original and candidate probes run sequentially, without network, writing only inside their own scratch directory. CPU/RAM limits equal corresponding production jobs; probe swap additionally capped at 128 MiB.

Operational edge, fixed timestamp and identical fixtures, network fetches replaced by the same explicit offline exception:

| Metric | Original | Candidate |
|---|---:|---:|
| Measured function wall time | 139.03 s | 22.70 s |
| Process CPU time | 10.34 s | 2.27 s |
| Process peak RSS | 173,728 KiB | 115,576 KiB |
| systemd reported swap peak | 102.8 MiB | 0 |

All five output files byte-identical; same 23 requested book tokens in the same order. No new fast pairs in this actual-state replay; synthetic selector tests separately exercise pending entries and ties. This proves unchanged offline replay behavior, not actual market fills or profit. Candidate systemd memory-peak summary was implausibly low; use process RSS, not that summary, for resident-memory comparison.

## Evidence and rollback

Local evidence: `outputs/server_memory_repair_2026-09-08/`.
Server stage: `/opt/weather-hunt/state/server68/outputs/memory_repair_20260908_v1`.
Installer requires both writers idle, holds their existing locks, validates current hashes and complete runtime identity, checks successful same-input probes, backs up exactly six target files, atomically replaces them and rolls back on installation verification failure. Natural production success remains a separate requirement.


Official full-journal replay (same 1,857 passports, same 49 station/day requests):

| Metric | Original, cold | Candidate, cold | Candidate, cache hit |
|---|---:|---:|---:|
| Function wall time | 389.88 s | 354.89 s | 33.38 s |
| Process CPU time | 47.38 s | 49.35 s | 5.01 s |
| Peak RSS | 194,712 KiB | 183,404 KiB | 175,092 KiB |
| Cache saved | No | 915,244 bytes | 915,244 bytes |

All three board SHA-256 values: `f6d73a67a91e6f0a04cc1075201277e2416ecb400c68b201f197f1112c251fe8`.
All three request SHA-256 values: `699514d61f0e54f7062aee1cc9a0ca5f160b2477d5fcdcc1dbc573bc26244c6d`.
The cold candidate uses slightly more CPU for compression; the repeat-run benefit
comes from a verified cache hit. Both cold cgroups hit their 256 MiB limit with
zero swap. This phase benchmark is not a measurement of the whole network collector.

First production cache preparation is constrained to a verified **full-journal**
prefix checkpoint plus all complete subsequent journal rows, while holding the
existing collector lock. SHA-256 of the entire current journal prefix must equal
the fixture manifest. File identity must remain unchanged through suffix folding
and checkpoint writing. The result is checksum-verified again. No latest-only
seed, official-result rewrite, or journal truncation. An additional test verifies
suffix equivalence to full replay and rejection of a changed prefix.


## Installation receipt

Installed at `2026-09-08T09:49:39.418798+00:00`. Backup:
`/opt/weather-hunt/state/server68/outputs/memory_repair_20260908_v1/backups/20260908T094927.193216Z`.
Full identity audit: 643/643 PROVEN. Six target files only; CPU quotas remain
15% / 10%, MemoryMax 256 / 160 MiB. No timers changed or running services killed.
The operational-edge RuntimeDirectory is ephemeral; installer recreates the
missing lock directory/file without truncation and verifies lock inode stability.
Initial busy and missing-lock attempts stopped before modifying production.

First cache verified against the 526,486,152-byte original journal prefix,
SHA `2edc6802b629da5ed20d0877bca32ad2e78dd43f97ed3c7fba26e77ef83e0fa3`,
plus 211,390 bytes / 36 suffix rows. All 1,857 historical rows retained.
Primed cache 916,110 bytes, SHA
`f3be3812ad21fdb9c7f6c0744e03b38a4c176c5024ef2961ffc8da37075dc644`.
Installed hashes are preserved in `outputs/server_memory_repair_2026-09-08/install_receipt.json`.


## Natural production verification

- Official collector: automatic run `09:51:06–09:54:54 UTC`, success. Journal diagnostic explicitly `cache_mode=hit`, 1,857 history rows. Whole-job peak memory **194,850,816 bytes (185.82 MiB)**, swap peak 0, CPU **12.86 seconds**, wall **3m48s**. Last observed old run `09:36:19–09:44:56`, **8m37s**, peak **268,500,992 bytes (256.06 MiB)**. These are successive live runs; the strict identical-input comparison is above.
- Operational edge: first automatic run `09:51:26–09:51:58 UTC`, success; peak **110,399,488 bytes (105.29 MiB)**, swap peak 0, CPU **2.72 seconds**, wall **32 seconds**. Report published with 23 lifecycle evaluations and 0 trading mutations. Second automatic run `09:54:08–09:54:33`, success, CPU 2.50 seconds; systemd did not retain its memory peaks, so they are not reported as zero.
- Full code identity still **643/643 PROVEN** after both natural runs. All six installed hashes match the installation receipt.
- After publication, cache is **914,664 bytes** and checksum-valid against the **current** journal identity (526,803,237 bytes), with the installed collector SHA and 1,857 history rows. This verifies continued checkpoint maintenance, not merely reuse of the initial seed.
- Evidence: `natural_1.json`, `natural_2.json`, `natural_verified_receipt.json`, `last_old_runtime_observation.json` under the local evidence directory. The last-old observation transcribes a direct tool result; its precise capture timestamp was not retained and is not invented.
- No timer or service resource-limit changes. No real orders, live, risk, Telegram, paused-city, source-policy, or frozen model/strategy changes. Profit and whole-server capacity remain separate questions; this repair covers two measured bottlenecks.


## Temporary fixture cleanup

The 12 probe payload files were archived **on server**, all contents read back and
SHA-256 verified, then only their own uncompressed copies removed. Archive
`/opt/weather-hunt/state/server68/outputs/memory_repair_20260908_v1/fixture.tar.gz`:
76,203,367 bytes (72.67 MiB), SHA
`cbeb11da12f76bd9dd0bdc1052f6100d79052ab503e73b68577f6d507be46c4b`.
Original temporary payloads 622,031,128 bytes; approximately 520.54 MiB reclaimed.
Production journals, old cache and installation backups retained. No working-data
export. Archive task succeeded under CPU25% / MemoryMax96MiB and is not recurring.
For replay, unpack into an isolated scratch directory and preserve/reconstruct
fixture journal identity before using its disposable cache; cold replay remains
available. The production installer should not be rerun after successful install.
