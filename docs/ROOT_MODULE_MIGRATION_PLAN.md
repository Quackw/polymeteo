# Root Module Migration

Status: completed on 2026-08-26.

## Result

The repository root contains exactly three Python runtime contracts:

- `polymeteo_unified.py` — application/runtime entrypoint;
- `project_config.py` — environment and configuration boundary;
- `project_paths.py` — repository and runtime path boundary.

The former compatibility wrappers were removed after every tracked Python
consumer was migrated to its canonical domain import. Examples:

```python
from core.project_runtime import fetch_text
from evidence.project_temperature_truth import build_temperature_truth_contract
from trading.project_trading import contract_anchor_temperature
```

## Guardrails

- `config/root_python_runtime_contracts.txt` is the root allowlist.
- `config/root_python_compatibility_wrappers.txt` is intentionally empty.
- `scripts/project_structure_guard.py` rejects unexpected root modules.
- `tests/test_root_package_migration.py` verifies the compact root and direct
  canonical imports.
- The server-safe bundle copies explicit canonical package paths; it does not
  depend on deleted aliases.

Do not reintroduce a root wrapper to shorten an import. A new compatibility
surface requires a documented external consumer, an owner, a retirement plan,
and focused regression coverage.
