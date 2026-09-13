# Remaining heating evaluation owner

Installed 2026-09-12 on server68 as a diagnostic ExecStartPost after the ten-city hourly archive. No timer was added. The scorer reads the hourly archive read-only and writes isolated score_v2/{scores.sqlite,latest.json} (score_v1 retained as historical output) beneath /opt/weather-hunt/state/server68/outputs/atomic_probability_passport/hourly_context_v1.

Inputs: immutable saved hourly curves, observation anchors, calculation ID, station/local day, and same-source later observations. The 30–40 minute checkpoint forecast is reconstructed from frozen inputs; it is not a claim that an earlier trading engine issued that point forecast. Old records without a code ID remain a separate LEGACY_VERSION_UNRECORDED group.

Scores: checkpoint temperature error against persistence; after local day end plus 30 minutes, sampled remaining-gain error with coverage checks. At least two future observations, gaps at most 65 minutes, final observation within 30 minutes of midnight. These are explicit research sampling criteria, not proof of continuous coverage or official settlement. Corrected/conflicting labels are quarantined. No calibration fitting or trade influence.

Imports are incremental by source row ID with identity continuity checking, limited to 256 runs per invocation. Changed station-days and pending predictions are evaluated; identical score rows are not rewritten. Metrics first aggregate within station/day/model/calculation version. Source and scoring databases are separate. Score DB limit 64 MiB; filling the limit produces an explicit ERROR and requires managed archiving, not silent deletion.

Proof and rollback: outputs/heating_score_20260912/REPORT.md, installation.txt, checks.json, natural_verification.json. Runtime unit drop-in 96-remaining-heating-score-v1.conf. Rollback only removes this exact new drop-in after hash verification and daemon-reload; retain the score DB and source archive. Trading, risk and Telegram are unchanged.

## 2026-09-12 wait-state repair

Active policy sampled_heating_score_v2_wait_states separates PENDING_SOURCE_PROGRESS from an archived window gap. The 30–40 minute observation window and numeric errors are unchanged. Waiting is bounded by window end plus 30 minutes; late observations may still resolve an overdue gap. Other providers are named, never substituted. Previous score_v1 is retained; its initial generic gap counts are superseded by this more precise status policy. Proof: outputs/heating_gap_audit_20260912/REPORT.md.
