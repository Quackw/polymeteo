# Phase 3 Status Report

## Что внедрено

### Monitoring
- canonical live status:
  - `monitoring/live_status.json`
  - `monitoring/live_status.csv`
- canonical nightly status:
  - `monitoring/nightly_status.json`
  - `monitoring/nightly_status.csv`
- shared summary:
  - `monitoring/summary.md`
- planning doc:
  - `monitoring_plan.md`

### Shadow / challenger
- champion/challenger policy doc:
  - `model_champion_config.md`
- nightly shadow artifacts:
  - `reports/analysis/shadow_metrics.csv`
  - `reports/analysis/shadow_evaluation_report.md`

### Decision Lab
- nightly lab outputs:
  - `reports/analysis/decision_lab_output.csv`
  - `reports/analysis/decision_lab_report.md`
- report already includes:
  - “Что работает хорошо”
  - “Что деградирует”
  - “Что сделать в следующую фазу”
  - “Agent Tasks”

### Preview gate stats
- richer preview gate logging now includes:
  - signal signature
  - decision
  - blocking reason
  - confidence threshold
  - confidence margin
- outputs:
  - `reports/analysis/preview_gate_log.csv`
  - `reports/analysis/preview_gate_history.csv`
  - `reports/analysis/preview_decision_timeline.csv`
  - `reports/analysis/preview_decision_timeline.md`
  - `reports/analysis/preview_gate_stats.md`
  - `reports/analysis/policy_gate_report.md`

### Agent control plane
- governance doc:
  - `agent_control_plane.md`

## Текущее состояние
- Live contour:
  - status = `degraded`
  - `metar_pipeline = fresh / healthy / noaa_primary`
  - main visible issue = `ltac_published_surface`
- Nightly contour:
  - status = `ok`
  - module blocks = `10/10 ok`
  - artifact completeness = `95/95 present`

## Что ещё осталось
- Monitoring gaps:
  - runtime error frequency still uses a coarse log-tail counter; it is useful, but not yet windowed into a cleaner “recent 15m / 1h” signal.
  - live monitoring currently reflects preview gate counts from the latest available gate log, not a dedicated cycle-by-cycle monitoring table.

- Challenger gaps:
  - ECMWF challenger coverage is still only as strong as the available benchmark cache.
  - challenger layer is good enough for nightly shadow verification, but not yet strong enough for any promotion decision.

- Decision Lab gaps:
  - Decision Lab is currently advisory, not enforcing runtime changes.
  - it is useful for next-step prioritization, but still needs broader signal/model coverage before becoming a richer research control panel.

- Preview gate gaps:
  - current snapshot still reads `too_strict`, which is useful as a warning but not yet a final policy conclusion.
  - next step is to separate startup / late-day / true policy pressure more cleanly across longer runtime history.

## Следующий порядок работ
1. Refine monitoring windows so error/freshness pressure is measured over cleaner rolling intervals.
2. Expand challenger coverage and longer evaluation windows before using shadow metrics for stronger policy proposals.
3. Let preview gate history accumulate for several cycles/days, then tune strictness using real blocked/allowed distributions instead of one-off snapshots.
