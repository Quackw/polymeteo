# Tech Debt Inventory - 2026-04-28

## Scope

Scan command:

```bash
rg -n "\b(TODO|FIXME|HACK|XXX|NOTE)\b" -g "*.py" -g "!external/**" -g "!trader/**" -g "!.venv/**" -g "!venv/**" .
```

## Result

No actionable `TODO`, `FIXME`, `HACK`, or `XXX` markers were found in production Python modules.

The only exact `TODO/FIXME/HACK/XXX` hits are inside `scripts/full_project_audit.py`, where those words are part of the audit scanner itself:

| File | Lines | Priority | Read |
| --- | --- | --- | --- |
| `scripts/full_project_audit.py` | 322, 368, 382 | P3 | Intentional scanner strings, not unresolved implementation debt. |

## NOTE Hits

The broader `NOTE` scan produced path constants such as `PARIS_TMIN_ARCHIVE_NOTES_PATH`, `HOURLY_NOTES_PATH`, and settlement labels like `NO_MARKET_NOTE`. These are not inline technical-debt comments and do not require code changes.

Examples:

| File | Pattern | Read |
| --- | --- | --- |
| `project_paris_tmin_market.py` | `PARIS_TMIN_ARCHIVE_NOTES_PATH` | Report path constant. |
| `project_llbg_hourly_archive.py` | `NOTES_PATH` | Report path constant. |
| `project_paris_dual_readiness.py` | `NO_MARKET_NOTE` | Settlement evidence label. |
| `scripts/build_moscow_archive_readiness.py` | `HOURLY_NOTES_PATH` | Report path constant. |
| `scripts/build_london_archive_readiness.py` | `DAILY_MAX_NOTES_PATH` | Report path constant. |

## Critical Debt

No P0/P1 inline debt markers were found.

## Remaining Managed Debt

| Item | Priority | Owner Path | Next Action |
| --- | --- | --- | --- |
| Root-level module count remains high. | P2 | `docs/PROJECT_STRUCTURE_MAP.md` | Continue domain-by-domain migration only after green tests. |
| London WU/EGLC settlement mismatch remains a trading blocker. | P1 | `reports/audit/08_gap_analysis.md` | Keep London gated until settlement evidence factory confirms source alignment. |
| Paris Tmin still needs settlement/CLOB evidence before trading-ready. | P1 | `reports/analysis/paris_dual_readiness_passport.md` | Keep at pilot until settlement >=7/10 and CLOB >=10 unique snapshots. |

## Verdict

No critical inline code markers block deployment with limits. The remaining debt is evidence/readiness work, not hidden TODO/FIXME implementation debt.
