# Project Structure Map

## Canonical Rule

The canonical workspace is the Git root:

`/Users/mac/iCloud Drive (архив)/Documents/Погода`

`/Users/mac/Documents/Погода` is a symlink to this root.

## Source Layers

- Root Python modules: live bot, shared domain modules, and legacy root modules.
- `scripts/`: repeatable operators, build scripts, audits, and one-off analysis tools that are safe to run explicitly.
- `tests/`: unit and guardrail tests.
- `config/`: versioned configuration and contracts.
- `ops/`: deployment templates and service definitions.
- `docs/`: durable human-facing specs and operating docs.
- `models/metadata/`: versioned model metadata. Model checkpoints stay ignored.

## Runtime / Generated Layers

- `data/`: runtime state and evidence stores. Ignored.
- `reports/`: generated analysis output. Ignored.
- `logs/`: runtime logs. Ignored.
- `runtime/`: heartbeat and health state. Ignored.
- `monitoring/`: live status snapshots. Generated files ignored; README tracked.
- `external/`: downloaded/vendor datasets. Ignored.
- `trader/`: external/experimental trading workspace. Ignored.
- `local_artifacts/`: manual screenshots, prompts, temporary payloads, and local inbox items. Ignored.

## Why Root Python Is Not Mass-Moved Yet

The project currently has many root-level Python modules with direct imports.
Moving them in bulk would create high regression risk for the Telegram bot,
nightly jobs, tests, and evidence scripts.

Professional cleanup path:

1. Keep runtime stable.
2. Add structure guard reports.
3. Move only one domain at a time.
4. Add import compatibility shims if needed.
5. Run targeted tests and healthcheck after each migration.

## Domain Migration Targets

Future optional packages:

- `polymeteo/runtime/`: bot runtime, day state, health, Telegram card flow.
- `polymeteo/sources/`: METAR, WU, upstream, PWS, station consensus.
- `polymeteo/markets/`: Polymarket client, market evidence, trade feed.
- `polymeteo/cities/`: London, Paris, Ankara, Istanbul, LLBG city-specific logic.
- `polymeteo/reports/`: report builders and readiness/evidence packs.

Do not create these packages in one giant move. Migrate only when a module group
has tests and clear import boundaries.

## Guard Command

Run:

```bash
python3 scripts/project_structure_guard.py
```

Outputs:

- `reports/analysis/project_structure_guard.md`
- `reports/analysis/project_structure_guard.csv`
