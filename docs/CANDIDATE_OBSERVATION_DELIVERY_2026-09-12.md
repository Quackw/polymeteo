# Candidate observation delivery — 2026-09-12

Read `outputs/candidate_delivery_repair_20260912/REPORT.md`, `ACCEPTANCE.json`
and `ROLLBACK.md`. Runtime owner: server68, `/opt/weather-hunt/new-chat`.

Seven research airports LFPB/CYYZ/MMMX/FACT/ZGSZ/SBGR/LTAC now share the existing
AWC batch and bound raw-observation path. Paper city scope remains the old ten;
`research_airport_scope_v1` is NOT an admission list. HKO retains its own source.

US collector canonical file changed; API timeout/missing response retains the
last bound context (original observation and first-receipt clocks) for at most
two hours of storage. The 1800-second calculation freshness limit is unchanged.
Receipt state `outputs/airport_context_receipts_v1.json` is bounded by the list.

Candidate diagnostic is a separate post-step91 on the existing two-minute US
collector, writing `/opt/weather-hunt/state/server68/outputs/candidate_hourly_context_v1`.
The prior active-ten release/post-step90 and evidence databases are unchanged.

Actual ladder service runs:
`/opt/weather-hunt/state/server68/candidate-delivery-v1/releases/20260912T153100Z/work/capture_temperature_ladder_books.py`
selected by `zz-candidate-observation-delivery-v1.conf`. This copies the actual
`disk-growth-repair-v1/releases/20260911T192707Z` version and changes ONLY the
context loader; preserve disk-pressure optimizations. Changing only the canonical
ladder file is insufficient. Always inspect the effective systemd ExecStart.

Installation manifest is `candidate-delivery-v1/installation.json`, including
follow-ups. Original files and runtime release remain backed up. Preserve all
positions, archives and diagnostic SQLite data during rollback.

Acceptance: 79 tests; real saved-response replay 14/14 GFS/ICON diagnostics;
ordinary source cycles, unchanged-input skip and one full new ladder+passport
confirmed. All seven passport temperature/time/IDs bound consistently. Active-ten
20/20 available. Latest candidate report 6/14 available (LFPB/MMMX/LTAC); four
hourly METAR streams were stale at this time. Receipt→diagnostic measured 12.9s
Paris, 14.4s Mexico City; not provider→receipt latency or population percentiles.
No paper admission, live, orders, risk, calibration gate or Telegram changes.
