# 08 Gap Analysis

## Implemented / Present Signals

- `Ensemble sources`: `PRESENT`
  - `project_istanbul_free_ensemble_sources.py`
  - `project_london_dual_temperature_ensemble.py`
  - `project_ecmwf_ai_benchmark.py`
- `GribStream integration`: `PRESENT`
  - `project_istanbul_free_ensemble_sources.py`
- `London EGLC readiness`: `PRESENT`
  - `project_london_eglc_readiness_blueprint.py`
  - `project_london_settlement_evidence_factory.py`
- `Paris Tmin settlement`: `PRESENT`
  - `project_paris_tmin_settlement_verification.py`
  - `project_paris_tmin_evidence_refresh.py`
- `Trading gate logic`: `PRESENT`
  - `runtime_preview_gate.py`
  - `project_product_control_layer.py`
  - `project_network_readiness_repair_v3.py`
- `Morning Brief v2`: `PRESENT`
  - `project_weather_scene_narrative.py`
  - `project_scene_markers.py`
  - `project_atmosphere_emoji.py`
- `System Source Reliability Hardening`: `PRESENT`
  - `project_system_source_reliability_hardening.py`
- `Paris Tmin CLOB Backfill`: `PRESENT`
  - `project_paris_tmin_market_intelligence.py`
  - `project_paris_tmin_evidence_refresh.py`

## Gaps / Uncertainties

- Ensemble exploration code exists, but production integration status must be verified through runtime cards and reliability reports.
- GribStream token/source may be configured locally, but `.env` is intentionally not audited for secret values.
- London readiness and settlement evidence factories exist, but London remains gated until WU/EGLC mismatch evidence is sufficient.
- Paris Tmin has settlement/CLOB evidence code, but readiness still depends on verified sample gates.
- Morning Brief/card narrative components exist, but final Telegram UX must be checked from bot output, not only code presence.

## Developed But Needs Evidence Confirmation

- Free Ensemble Exploration Pack: code present; verify latest generated `reports/ensemble/` artifacts locally.
- Source Reliability Hardening Pack: code present; verify latest `reports/analysis/reliability_gate_*` outputs.
- London EGLC Blueprint: code present; verify settlement sample count and mismatch root cause report.
- Paris Tmin CLOB Backfill: code present; verify CLOB unique market snapshots, not bucket rows.
