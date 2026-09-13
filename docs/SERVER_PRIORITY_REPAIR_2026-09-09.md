# Server68 priority repair, 2026-09-09

User authorized source/server repair segment, priority server load. Production orientation confirmed. No live, risk, orders, Telegram or trading-city gates changed. Paused cities still have collection/archive/legacy research: pause of new entries is not global shutdown. Do not claim all background scopes are reduced to ten cities.

## Installed

1. Nested canonical-entrypoints SHA repaired in code-identity manifest. Both registries subsequently had no source hash drift; paper-evidence health and deadman returned success. Backups in server68 outputs/server_repair_20260909.
2. Derived remaining-gain evaluator attempts coalesced to300seconds via ExecCondition and small timestamp under its own output. Forecast journal continues unchanged; all appended records remain for future incremental reading. Service skip is not scored-success. Gate under state/server68/evaluator_load_gate_v1, dropin95-coalesce-derived-evaluation.conf; receipt pins files. Remove dropin and daemon-reload to restore previous frequency.
3. Evaluator serialization first changed to avoid encoding checkpoint payload twice. Exact checkpoint bytes match before/after appending on isolated fixture. This alone FAILED old-cap canary; not accepted as sufficient repair.
4. Streaming finalized-passport reader retains relevant proven rows rather than whole11MiB document. Exact score/count equality on immutable real snapshot with3340logicalreceipts. Old3%CPU/64MiB/30s canary passed:3367journalreceipts,1968scored. Installed from exact current source; backups evaluator_backup and evaluator_stream_backup. No model math/labels changed. Local test initially blocked on missing newer server dependency; matching-environment test passed. Parser expects current dictionary passport schema and limits single value4MiB, rejects malformed/truncated data.
5. Source-bridge maxpasses4→1 (one pass still visits both lanes). Changed inputs remain unacknowledged for the next event/timer. Isolated function test proves changed input is not acknowledged. First regular bounded run completed, pendingfalse; later run13.69s, onechangedlane, onejournalread. Not a measured global CPU improvement; samples are not matched workloads. Backup bridge_backup, both manifests/nested SHA maintained.

## Load evidence and limits

Server68 has2CPU. Before repair load~7.8 with CPU pressure~98% and active swap. Ten-second same-cgroup sample: sourcebridge29.8% ofoneCPU, WU14.8%, marketcalibration10.1%, outcomes7.8%. Transient units omitted from this delta when not present at both samples; not whole-machine accounting. Later load fluctuated3.1–8.1, so stable relief NOT proven. Existing observation polling not slowed. No blanket process kills or archive deletions.

## Still open

- Transition owner replacement has current state hash different from both pending-intent previous/next. Journal has NO appended suffix from that intent (actual size equals journal_before offset795938).23nonempty temporary states scanned, none match expected previous hash. No state reset, intent deletion or invented continuation performed.
- Satellite archive lastfailure unresolved; available journal window empty, no.partialfiles found. Must establish failure cause before retrying heavy archive.
- Need sustained load/queue latency measurements and check recurring evaluator completions. Existing old failed canaries not cleared to disguise failures.

## Final acceptance and unresolved scope, 09:55 UTC

Streaming canary under oldlimits passed, but first actual unit STILL timed out:
09:53:17,CPU0.837592s. Thus old-limit production reliability NOT proven. Updated
95-coalesce-derived-evaluation.conf to CPUQuota10% for short bounded work only,
with300s attempt gate retained. Memory64MiB and timeout30s unchanged; Nice19 and
CPUWeight5 remain lowpriority. This is cadence/burst rescheduling after measuring
subsecond CPU cost, not a global CPU/RAM increase. Originaldropin and attemptclock
backedup under evaluator_load_gate_v1; receipt hash updated.

Working production canary completed; official_evaluation.json updated09:54:28.025230,
3367journalreceipts,1968scored. Later immediate source trigger skipped due gate;
empty ExecMain timestamps of that skip must not erase actual output proof.
Need several subsequent scheduled completions before claiming sustained repair.
Serverload latest3.53/4.01/4.95 versus initial7.77/7.01/5.94; uncontrolled workloads
and observed CPUsteal mean no causal sustained reduction claim. Main sourceworker
still processes all relevant source records; it is not narrowed toten cities.
Transitioncommit recovery and satellitearchive remain unresolved. No blind state
reset or data cleanup performed. Segment not fully completed.
