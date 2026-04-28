# No-Break Migration Matrix

| Area | Current path | Future home | Move now? | Risk | Preconditions |
|---|---|---|---|---|---|
| Live app/core | `polymeteo_unified.py` | `app/` | no | high | decomposition plan, wrappers, full tests |
| Forecast core | `project_forecast_*`, `project_confidence.py`, `project_taf.py` | `app/forecast/` | no | high | forecast regression suite |
| Truth/settlement | `project_temperature_truth.py`, `project_resolution_guard.py` | `app/truth/` | no | high | settlement regression suite |
| Monitoring | `monitoring/` | `monitoring/` | yes/keep | low | keep current shell |
| Source reliability | `project_source_*` | `monitoring/sources/` | no | medium | import map + wrappers |
| Trading future | `trading/` | `trading/` | yes/keep | low | keep shadow-only |
| Trader subtree | `trader/` | `local_artifacts/trader/` or `trading/execution_external/` | no | medium | decide if reusable |
| Market evidence | `project_polymarket_client.py`, `project_market_*` | `evidence/market/` | no | medium | CLOB/Gamma tests |
| City evidence | `project_london_*`, `project_paris_tmin_*`, `project_ankara_*` | `evidence/cities/` | no | medium | city tests |
| Analysis scripts | `scripts/build_*` | `analysis/scripts/` | no | low | script entrypoint inventory |
| Reports | `reports/` | `reports/current`, `reports/archive` | no | low | index first |
| Data runtime | `data/*.jsonl`, `runtime/` | no move | no | high | schema audit |
| Data raw | `data/*/raw` | `data/raw/` | no | medium | retention policy |
| External | `external/` | `local_artifacts/external/` | no | medium | manifest/recovery |
| Cache | `.pycache*`, `*.pyc` | delete | yes | low | cache-only cleanup |

CSV version: `reports/architecture/no_break_migration_matrix.csv`.
