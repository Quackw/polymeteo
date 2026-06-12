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
  - `docs/operations/monitoring_plan.md`

### Shadow / challenger
- champion/challenger policy doc:
  - `docs/architecture/model_champion_config.md`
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
  - `docs/architecture/agent_control_plane.md`

### Root support cleanup
- legacy monitor/manual surfaces keep root compatibility wrappers while the
  implementations live under `legacy/`
- LTAC support trio keeps root compatibility module aliases while the
  implementations live under `core/`
- city-reply support quintet keeps root compatibility module aliases while the
  implementations live under `core/`
- formatter/render bridge pair keeps root compatibility module aliases while
  the implementations live under `core/`
- Telegram weather card surface keeps the old root path as a compatibility
  module alias while the implementation lives under `core/`
- bot runtime support trio keeps the old root paths as compatibility module
  aliases while the implementations live under `core/`
- preview-gate and trade-feed/trading support surfaces keep the old root paths
  as compatibility module aliases while the implementations live under
  `gates/` and `trading/`
- the next large-card cleanup now has an explicit owner map in
  `docs/architecture/telegram_weather_card_owner_map.md`, so any follow-up
  split can happen by controlled internal zones instead of ad hoc edits
- the card schema/fixtures contract is extracted to
  `core/telegram_card_contract.py` while `core/telegram_weather_card.py`
  remains the public facade
- the card primitive helper zone is extracted to
  `core/telegram_card_primitives.py` while `core/telegram_weather_card.py`
  remains the public facade
- the low-risk card scenario primitive zone is extracted to
  `core/telegram_card_scenario_primitives.py` while
  `core/telegram_weather_card.py` remains the public facade
- the canonical card scenario builder and confidence-calibration graph are
  extracted to `core/telegram_card_scenario.py` while
  `core/telegram_weather_card.py` remains the public facade
- the standard-card reasoning and hint visibility slice is extracted to
  `core/telegram_card_standard_hints.py` while
  `core/telegram_weather_card.py` remains the public facade
- the standard-card field-builder slice is extracted to
  `core/telegram_card_standard_fields.py` while
  `core/telegram_weather_card.py` remains the public facade
- the market-reference / truth-note assembly seam is extracted to
  `core/telegram_card_standard_assembly.py` while
  `core/telegram_weather_card.py` remains the public facade
- the standard text-render assembly seam is extracted to
  `core/telegram_card_standard_render.py` while
  `core/telegram_weather_card.py` remains the public facade
- the quant/meaning/bucket-memory helper seam is extracted to
  `core/telegram_card_quant_primitives.py` while
  `core/telegram_weather_card.py` remains the public facade
- the compact quant support seam is extracted to
  `core/telegram_card_quant_support.py` while
  `core/telegram_weather_card.py` remains the public facade
- the legacy LLBG dashboard HTML/render seam is extracted to
  `legacy/monitor_llbg_dashboard.py` while
  `legacy/monitor_llbg.py` remains the public facade behind the existing root
  compatibility wrapper
- the preview gate reporting/rendering zone is extracted to
  `gates/runtime_preview_gate_reports.py` while
  `gates/project_runtime_preview_gate.py` remains the public facade
- the preview gate history/rollup/timeline zone is extracted to
  `gates/runtime_preview_gate_history.py` while
  `gates/project_runtime_preview_gate.py` remains the public facade
- the preview gate policy-row shaping/classification zone is extracted to
  `gates/runtime_preview_gate_policy.py` while
  `gates/project_runtime_preview_gate.py` remains the public facade
- the city reply presenter narrative/text helper zone is extracted to
  `core/city_reply_presenter_primitives.py` while
  `core/city_reply_presenter.py` remains the public facade
- the city reply presenter risk/conflict helper zone is extracted to
  `core/city_reply_risk_primitives.py` while
  `core/city_reply_presenter.py` remains the public facade and is now below
  the package large-module review threshold
- the minute runtime source-health derivation zone is extracted to
  `core/minute_runtime_source_health.py` while
  `core/bot_minute_runtime.py` remains the public facade
- the minute runtime watchdog incident/state seam is extracted to
  `core/minute_runtime_watchdog.py` while
  `core/bot_minute_runtime.py` remains the public facade and is now below
  the package large-module review threshold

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

- Phase 3 package review queue:
  - reduced from 4 rows to 0 after the latest telegram-card, minute-runtime,
    legacy-LLBG dashboard, and quant-render extracts.
  - no package cleanup review rows remain.
- `core/telegram_weather_card.py` is reduced from 3528 to 796 LOC after the
  latest Zone C, quant-helper, compact-support, and quant-render extracts.
- `legacy/monitor_llbg.py` is reduced below the package large-module review
  threshold after extracting `legacy/monitor_llbg_dashboard.py`.
- `package_cleanup_review_plan` now reports
  `review_rows=0 by_review_type={}`.

## Следующий порядок работ
1. Refine monitoring windows so error/freshness pressure is measured over cleaner rolling intervals.
2. Expand challenger coverage and longer evaluation windows before using shadow metrics for stronger policy proposals.
3. Let preview gate history accumulate for several cycles/days, then tune strictness using real blocked/allowed distributions instead of one-off snapshots.
