# Polymeteo infrastructure reliability goal — 2026-08-09

## Outcome

Keep paper/shadow evidence collection available under disk growth, log growth,
reader overlap, SSH scanning, and restart conditions without changing live,
risk, orders, or Telegram trading permissions.

## Repair sequence

1. **Closed-journal archive retry**
   - retry six times per UTC day instead of once;
   - never remove a source that is open, changed during compression, or failed
     restore verification;
   - publish retryable bytes/count and make paper health non-green until the
     retry succeeds.
2. **Early storage warning**
   - server 68 dead-man warning at 88%, critical at 92%;
   - server 174 warning at 80%, critical at 90%;
   - incidents are deduplicated in each server's local dead-man journal; the
     primary Telegram chat is not an infrastructure-alert route.
3. **Bound system logs**
   - journald keeps free disk space and has a hard size/age budget;
   - rsyslog rotates daily, compresses immediately, and keeps seven rotations;
   - project evidence journals are not part of this deletion policy.
4. **SSH availability hardening**
   - preserve the already-authorized root public-key route;
   - keep password and keyboard authentication disabled;
   - shorten unauthenticated sessions and cap concurrent attempts per source;
   - validate the staged config, reload, and prove a new independent key login
     before considering the change accepted.
5. **Legacy storage reduction**
   - separate the two active server-68 dependencies from the 11 GB legacy tree;
   - retain the current and one rollback release on server 174;
   - archive/delete only after exact consumer and rollback proof.

## Acceptance gates

- Archive: skipped-open source remains intact; next retry archives it; restored
  bytes/hash/line count match; no source is removed after a concurrent change.
- Storage: disk probes recover after a simulated threshold breach; no alert
  flood; project journals remain present.
- Logs: configuration parses on each host; retained usage falls under the cap;
  services keep running.
- SSH: `sshd -t` passes; effective settings match the contract; an independent
  new SSH key session succeeds after reload; rollback copies remain available.
- Runtime: failed units, OOM, disk, dead-man, source/ladder/atomic/Airport health
  are checked after two generations.
- Safety: live, risk, orders, Telegram trading actions, formulas, and paper
  position decisions are byte/behavior unchanged.

## Later decisions

- Add a non-root operator account only after recovery-console access is proven.
- Consider fail2ban only if per-source OpenSSH limits do not sufficiently reduce
  scanning; installation is not required for the current repair.
- Increase server-68 disk only if bounded archives/logs still leave less than
  the operating reserve under measured normal growth.

## Repair checkpoint — 2026-08-09 18:34 UTC

Completed and deployed:

- Journal-only WU compaction keeps the complete authoritative source proof but
  removes two value-identical copies from each appended ladder row. Four main
  generations measured 37.7–38.2 MB instead of 65.3 MB; three US generations
  measured 10.4–10.5 MB instead of 15.8 MB. Atomic passports remained complete
  with zero generation or intraday-evidence mismatches.
- The independent dead-man on servers 68 and 174 now uses stable semantic
  incidents, one confirmed warning-to-critical escalation, durable state, a
  SHA-256 state seal, and fail-closed quarantine for damaged state. Incidents
  remain local-only; neither dead-man may write to the primary Telegram chat.
- The archive worker now has a fair retry queue, strict generation-keyed retry
  ledger, crash-consistent outbox, idempotent manifest transactions, verified
  torn-tail recovery, atomic source claims, and deterministic preservation of
  superseded snapshots. A Linux `/proc` canary proved that an actually open
  source did not consume the one-file budget, while a closed peer archived and
  restored exactly; the open source archived exactly after release.
- Installed runtime identity is `PROVEN` for 110/110 entries. Live trading,
  orders, risk settings, formulas, and Telegram trading actions were unchanged.

Current operational boundary:

- At 18:22 UTC, server 68 used about 84.6% with 12.65 GB free. The measured
  post-repair whole-filesystem slope projected roughly 88.8% and about 9.2 GB
  free by UTC midnight. This is a projection, not a guarantee.
- The first real post-rollover archive is scheduled for 00:10–00:20 UTC on
  2026-08-10. Selection logic identifies about 7.47 GB of closed eligible
  sources, but their production compression/removal remains observationally
  pending until that cycle completes.
