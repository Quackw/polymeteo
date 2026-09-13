# Server68 contention audit — 2026-09-09

Read-only production inspection. Orientation passed 10:18:21 UTC for
68.183.9.4, /opt/weather-hunt/new-chat. No production changes or manual jobs.

## Direct measurements

45 one-second cgroup samples, 10:19:12–10:19:58 UTC (46.5 s wall).
Evidence: outputs/server68_contention_audit_20260909/cgroup_sample.json.
CPU percentages below are fractions of the entire two-vCPU server.

- Transition Canary 1: 9.87% CPU, 192 MiB memory limit reached, 261.1 MiB
  swap peak, 4,228 memory.max events and 96,363 major faults during sampling.
  No OOM event. Four completions in the inspected 20-minute systemd window
  consumed 17.971 / 17.374 / 17.682 / 19.769 CPU seconds; one log independently
  reported 192 MiB memory and 261.1 MiB swap peaks. Last observed run
  10:18:56–10:20:28 UTC. Unit allows unlimited swap and has no start timeout.
- Edge receipt: 96 MiB limit, 95.9 MiB memory peak, 3.2 MiB swap, seven
  memory.max events, 22 major faults. Smaller pressure contributor.
- Economic dedup: 128 MiB limit reached, 51 memory.max events, zero observed
  swap and major faults. Reclaim pressure is proven; swap is not.
- CPU quota waiting: ladder health 40.27 s, early inertia 43.25 s,
  aviation enrichment 38.99 s, economic dedup 37.59 s. These counters are
  cgroup throttling time, not additional CPU consumption.
- Mean 10.1 / peak 14 service groups each consumed >10 ms CPU within a
  sampled one-second interval. This is overlap within intervals, not an
  instantaneous runnable-process count.

Sampling can miss subsecond jobs. Per-service memory peaks are not simultaneous.
System CPU, hypervisor steal and total swap throughput were measured in the
preceding user-turn audit; do not treat those older samples as simultaneous.

## Code and dependency evidence

work/run_transition_canary1_observer_v1.py:202–218 retains receipt lists and
all previous cards. _card_rows (line 47) appends every parsed card to a list.
Inputs observed: cards.jsonl 46,681,351 bytes; upstream journal.jsonl
36,315,458 bytes; incremental_state.json 2,596,844 bytes. An incremental
bundle index exists, but this does not prevent full receipt/card loading.
The memory-limit/swap problem is proven. Exact allocation attribution still
needs a bounded isolated profile before implementing the repair.

temperature-ladder-books.service.d/55-wu-intraday-settlement-station.conf
declares Wants and After on weather-wu-intraday-station-observations.service.
Thus ladder collection is ordered after the WU history job when both start.
The WU command uses active targets plus two priority sources, with limit 12.
This dependency proves potential blocking; exact lost market latency was
not measured in this audit.

## Other freshly confirmed failures

- Five-city observation pilot v1 and pilot v2: exit code 1,
  sqlite3.OperationalError: database is locked.
- v2 traceback reaches work/run_five_city_pilot_v2.py:64, commit of history
  in the pilot database. Do not misidentify this as a proven collision in
  numeric_cache.sqlite. Lock owner has not been identified.
- Five-city error score: 60-second timeout, SIGTERM, 160 MiB memory limit.
- The /var/crash read-only error occurs in the exception reporter and is
  secondary to SQLite locking, not evidence that the production disk is RO.

## Recommended repair order (not performed)

1. Bound/stream retained Canary history, preserve deduplication and exact output
   equivalence on immutable fixtures. Do not blindly raise limits or disable it.
2. Identify SQLite lock owners and shorten conflicting transactions. Repair
   pilot delivery and evaluator timeout with separate evidence.
3. Separate nonurgent research timing from collectors where dependencies allow;
   preserve event timestamps, closeouts and open-position monitoring.
4. Measure end-to-end source and market latency before changing WU ordering.

Live trading, risk, orders and Telegram unchanged.
