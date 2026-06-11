# Reports Analysis

`reports/analysis/` is the generated board/output surface for operator and
diagnostic reports. Most files here are runtime artifacts and remain ignored by
git.

## Retention Classes

| Class | Meaning | Default handling |
| --- | --- | --- |
| `keep` | Operator contract, schema, or canonical latest artifact | Keep in place |
| `30d` | Short-lived diagnostics | Eligible for archive after 30 days |
| `90d` | Audit/debug evidence | Eligible for archive after 90 days |
| `archive` | Historical output no longer read by active jobs | Move under `reports/analysis/archive/` or `reports/archive/` |

## Layout

- `manifest.csv`: lightweight inventory schema for tracked report governance.
- `metoffice_quota_assessment.md` and `source_repair_status_2026-04-28.md`:
  curated operator evidence retained in git; all other generated reports stay
  ignored unless explicitly added to the manifest.
- `current/`: future location for canonical latest pointers or curated latest outputs.
- `archive/`: future staging area for old generated analysis files.

As of the current Phase-1 hygiene baseline, only a very small tracked subset is
kept under `reports/analysis/`:

- `README.md`
- `manifest.csv`
- `metoffice_quota_assessment.md`
- `source_repair_status_2026-04-28.md`
- `current/.gitkeep`
- `archive/.gitkeep`

Everything else in this subtree should be treated as generated runtime output
unless it is deliberately promoted into the manifest as curated evidence.

Do not delete or move generated reports directly. First add them to the
manifest, confirm no active consumer reads the old path, then archive with a
dry-run plan.

The dry-run archive plan separates consumer-referenced reports from
unreferenced generated artifacts. A report with tracked code/docs references is
never move-ready, even if the age-based retention class says it is old enough to
archive. Unreferenced reports still require the retention window to mature
before a separate apply tool can move them.

The archive plan also publishes a small archive horizon for unreferenced review
rows: the next paths expected to become archive candidates and whether any are
due within seven days. This is an operator planning signal only; it does not
move files and it does not override consumer-reference checks.

The reports inventory publishes total size, large-file review count, and the
largest generated files so bloat cleanup can be planned before storage pressure
turns into an operational problem.

Current measured baseline from the 2026-06-11 dry run after active-consumer
manifest promotion:

- inventory: `files=2085`, `total_size_bytes=657520777`,
  `large_file_review_rows=0`, `archive_candidates=0`;
- retention classes: `30d=1520`, `90d=536`, `keep=29`;
- archive plan: `planned_rows=536`, `move_ready_rows=0`,
  `review_required_rows=536`, `consumer_referenced_rows=195`,
  `unreferenced_rows=341`;
- first unreferenced archive candidates are expected in about `34.32` days
  unless an operator explicitly approves a narrower manual archive batch.

Consumer-reference review splits the `195` referenced archive-plan rows into:

- `active_code_reference=0`: active package/runtime consumers are now promoted
  into `manifest.csv` as `keep`;
- `script_or_analysis_reference=126`: review script/analysis consumers before
  archive;
- `soft_reference_rows=60`: docs/tests/legacy/experiment references that may
  become archive candidates after manual review;
- `candidate_after_reference_review_rows=56`: the first practical cleanup
  queue after soft-reference review.

Script/analysis consumer review splits the `126` script/analysis-referenced
reports into `154` concrete consumer edges:

- `runner_or_systemd_edges=0`: no current runner/systemd path is blocking this
  reports cleanup layer;
- `candidate_migration_edges=97`: direct/pattern script consumers that can be
  migrated to manifest/current pointers in controlled batches;
- `analysis_module_edges=43`: analysis modules that need owner review before
  archive;
- top families are `polymeteo`, `london`, `moscow`, `istanbul`, and `network`.
- `reports_analysis_script_consumer_summary.csv` is the consumer-level queue:
  `35` consumers, led by `analysis/project_network_readiness_completion.py`,
  `scripts/build_moscow_shadow_role_decision.py`,
  `scripts/polymeteo_discrepancy_resolution_audit.py`,
  `scripts/build_london_archive_readiness.py`, and
  `scripts/polymeteo_decision_quality_dashboard.py`.

Large generated artifacts are not treated as immediate cleanup debt on day one.
They first appear as `retain_recent_large`, then graduate to
`review_large_file` after two weeks if they are still sitting in place.

`scripts/reports_analysis_archive_apply.py` is the only approved helper for
moving generated reports from `reports/analysis/` into its archive subtree. It
runs in dry-run mode unless `--execute` is supplied, refuses to overwrite
destinations, and only moves rows already marked `move_ready=true` by the
archive plan.

`scripts/project_quality_gate.sh` runs the reports inventory and archive plan in
guard mode. It fails if required governance files disappear or if the retention
policy produces move-ready archive candidates that have not been handled in a
separate controlled cleanup batch.
