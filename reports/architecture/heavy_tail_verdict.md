# Heavy Tail Verdict

Generated: 2026-04-28

## What Creates The Main Cognitive Drag

The project is not overloaded because the product is useless. It is overloaded because several different layers live in the same visual space:

- live Telegram/runtime code
- settlement evidence factories
- source reliability audits
- city-specific research packs
- raw historical weather archives
- CLOB/Polymarket evidence
- old reports and task specs
- external backtesting repo/data
- future trading bot shell

The biggest drag is not line count alone. It is that live code, research code, heavy local data and historical reports are visually adjacent.

## Main Heavy Zones

| Zone | Size | Verdict |
|---|---:|---|
| `external/poly-market-backtesting/data` | ~6.2 GB | biggest local-heavy block; should be outside daily workspace shell |
| `data/` | ~483 MB | valuable evidence/runtime/archive; keep but classify |
| `reports/analysis` | ~110 MB | useful memory, but should be indexed/current-vs-archive |
| `trader/.venv` | ~112 MB | local env inside future/legacy trading subtree; should not be part of mental core |
| root Python modules | 161 files | live import risk; classify before migration |

## What To Keep Visible Daily

- `polymeteo_unified.py`
- `project_parallel_consensus.py`
- `monitoring/`
- `trading/`
- `project_trade_feed.py`
- `project_temperature_truth.py`
- `project_polymarket_client.py`
- current reports index
- active reliability/trading dashboards

## What To Move Out Of Daily Attention Later

- `external/` after manifest and path review
- stale reports into `reports/archive/`
- raw historical dumps into clearer `data/raw/` ownership buckets
- city research packs into `evidence/cities/`
- analysis-only scripts into `analysis/scripts/`

## What Not To Touch Now

- live runtime imports
- truth/settlement contracts
- `data/source_verification.jsonl`
- runtime snapshots/feeds
- WU/Polymarket evidence files
- `external/` and `trader/` until owner/use is decided

## Verdict

The correct next cleanup is a shell cleanup, not a refactor. The project needs navigation, manifests, and cache removal now; package migration later. A big aesthetic move would be higher risk than benefit while the trading bot shell is being prepared.
