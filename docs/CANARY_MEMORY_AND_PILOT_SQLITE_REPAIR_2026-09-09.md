# Canary memory and pilot SQLite repair — 2026-09-09

User authorized repairs after read-only contention audit. Server68 orientation
passed 10:26:41 UTC. No live, risk, orders, Telegram or model formula changes.

## Canary — installed and naturally exercised

Exact production work/run_transition_canary1_observer_v1.py was retrieved;
the older local root version was not deployed. Historical cards now retain
only report/deduplication fields in memory. Last 20 current-boundary cards
remain complete for latest_cards. Journals are not rewritten or truncated.
The upstream receipt list still loads in full; further optimization is possible.

Two isolated full-run comparisons used frozen real inputs, intercepted output
writes, and a fixed timestamp. Both had identical hashes across report,
incremental state and proposed appended records:

- 7,480 historical cards, no new cards: old RSS 284,588 KiB; new 152,908 KiB.
- Three last cards removed only from a test copy: both regenerated exactly
  three cards; old RSS 309,156 KiB; new 178,236 KiB; outputs identical.

Evidence and reproducible scripts: outputs/canary_memory_repair_20260909/.
The test used a frozen bundle index, so the RSS comparison does not fully
measure production indexing; natural-run measurements below do.

Installed 10:33:36 UTC with optimistic original-hash guard, narrow backups,
atomic file replacement and automatic rollback on manifest verification failure.
SHA256 cd921cd104910178a300bdaf7c70cf9c07666cb9d01e582df4745753556bbfc8.
Updated both identity manifests, including the nested canonical-manifest hash.
Backup: /opt/weather-hunt/new-chat/outputs/canary_memory_repair_20260909/20260909T103336Z/.

Two ordinary post-install completions were recorded: first new_card_count=0,
4.907 CPU seconds; second new_card_count=1, 5.138 CPU seconds, systemd log
121.5 MiB memory peak and zero swap peak. Prior four observed runs used
17–20 CPU seconds, with one independently logged 192 MiB memory / 261.1 MiB
swap peak. This supports the scoped repair, not a whole-host capacity claim.
CPU/memory limits, timer schedules and trading gates were not changed.

## Pilot SQLite — WAL enabled, successful writes confirmed

v1/v2 databases were in DELETE journal mode. Logs showed database-is-locked
errors, including v2 history commit. A live /proc/locks sample also showed the
cached-math wrapper holding a READ lock on the v1 journal. This identifies a
reader class, not the exact blocker for every past failed commit.

A separate SQLite fixture reproduced writer failure with a concurrent reader
under DELETE and successful commit under WAL. Consistent SQLite online backups
were made before changing journal mode. No model/code identity or historical
rows were changed. Both databases passed quick_check after switching to WAL.
v2 was initially busy; a later attempt succeeded without stopping readers.

Backup and receipts:
/opt/weather-hunt/state/server68/outputs/pilot_sqlite_wal_repair_20260909/.

Post-repair evidence at 10:35:45 UTC:
- v1 natural run 10:35:12–10:35:40 completed, 2.584 CPU seconds;
  database 340 runs, latest cutoff 10:35:25.004991 UTC, mode WAL.
- v2 requested recovery run completed, 3.335 CPU seconds, 27.2 MiB memory,
  zero swap. Database 335 runs, latest ready time 10:35:12.949399 UTC, mode WAL.
  Another v2 run then started naturally at 10:35:40; completion was pending
  at this snapshot.

Rollback guidance: restore Canary code and both manifests from the same narrow
backup together. SQLite journal mode can be reverted to DELETE in an idle window
after a successful WAL checkpoint. Do NOT overwrite current databases with old
backups or remove WAL/SHM files: this would risk losing newly recorded history.

## Remaining work

Long-term concurrency and whole-server load need observation across more cycles.
The five-city error scorer's timeout, owner replacement state conflict and
satellite archive failure are separate unresolved issues. No claim is made that
all server68 problems are fixed.

Final follow-up: v2 natural run 10:35:40–10:36:11 UTC completed successfully,
3.027 CPU seconds, 16.8 MiB memory peak, zero swap. Thus both the requested
recovery run and the subsequent natural v2 run passed after WAL activation.
