# Polymeteo Reports Index

This index is the navigation shell for reports. It does not move or delete historical evidence.

## Current Operator / Architecture

- `reports/trading_bot_readiness.md`
- `reports/rollout_gates_summary.md`
- `reports/monitoring_runbook.md`
- `reports/consensus_engine_design.md`
- `reports/consensus_engine_verification_plan.md`
- `reports/architecture/project_inventory_v2.md`
- `reports/architecture/safe_cleanup_plan.md`
- `reports/architecture/heavy_tail_verdict.md`

## Audit / Guardrails

- `reports/audit/09_final_summary.md`
- `reports/analysis/reliability_gate_summary.md`
- `reports/analysis/network_city_readiness_matrix.csv`
- `reports/analysis/source_preflight_summary.md`

## Active City Evidence

- London: `reports/analysis/london/`, `reports/settlement/london/`, `reports/market/london/`
- Paris Tmin/Tmax: `reports/analysis/paris_*`, `reports/cards/`, `reports/ensemble/`
- Ankara: `reports/analysis/ankara_*`
- Istanbul: `reports/analysis/istanbul_*`
- Moscow: `reports/analysis/moscow_*`
- LLBG: `reports/analysis/llbg_*`

## Archive Policy

Reports should be moved to `reports/archive/` only after:

1. A current replacement exists.
2. No active test/script reads the old path.
3. The old file is linked from an archive index.

No report was deleted by the architecture shell audit.
