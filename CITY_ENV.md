# Goroda Worktree

This worktree is the canonical city workspace.

- Path: `/Users/mac/Projects/polymeteo-goroda`
- Branch: `codex/goroda`
- Scope: city onboarding, city health, source/closeout RCA, readiness and A-class reports.
- Do not change live execution gates, sizing, alert allowlists, or risk limits from this worktree.

Before city work, run:

```bash
python3.13 scripts/check_goroda_env.py
```

Canonical city report:

```bash
python3.13 scripts/run_city_a_class_program.py --no-refresh --no-refresh-rca
```
