# Flip paper OOM repair acceptance — 2026-08-03

## Scope

Paper-only runtime repair on server 68. No change to the v11 selection formula,
live trading, Telegram, risk, or orders. No blocking signal filter was added.

## Confirmed failure

- `weather-flip-paper-shadow.service` repeatedly loaded a 459 MB monolithic
  JSON state and died at a 1.25 GiB memory limit, with up to 1.5 GiB swap.
- `weather-city-learning-board.service` loaded a 76 MB full-position export
  under a 100 MB limit and died by OOM.
- 378 MB of the legacy state was `comparison_positions`; the runner also held
  bounded batches from four book files at the same time.
- The installed flip timer had a stale calendar expression and reported
  `Trigger: n/a` after restart.

## Repair contract

- Finished comparison positions are stored in deterministic JSONL archive
  batches. Aggregate totals remain in the hot state, so reports keep the same
  counts and official PnL.
- Full pre-compaction evidence for active comparisons and money positions is
  archived separately. The hot state retains every field needed for quote
  management, exact-token settlement, official accounting, decision passport,
  weather passport, and selected exit comparisons.
- The city-learning export contains only the facts consumed by the board, not
  repeated execution timelines and order books.
- Book files are processed sequentially in bounded per-file batches. Stored
  cursors preserve unread rows; no observation is silently dropped.
- Initial live bootstrap still advances every source cursor to EOF after
  seeding leaders, preventing historical rows from becoming prospective
  positions on the next cycle.
- Memory limits: flip observer 1 GiB RAM plus 256 MiB swap; city board 128 MiB
  RAM plus 64 MiB swap. CPU limits remain 15% and 10% respectively.
- Timer uses `OnCalendar=*-*-* *:04/15:30`; after deployment its next trigger
  was `2026-08-03 10:04:32 UTC`.

## Recoverable server-68 evidence

- Original state: `outputs/flip_paper_contract_state.json.pre_oom_repair_20260803`
  (459 MB).
- Intermediate checkpoints:
  `pre_active_compaction`, `pre_hot_card_compaction`, and
  `pre_money_card_compaction` for 2026-08-03.
- Finished comparison archive:
  `outputs/flip_paper_comparison_archive/*.jsonl`.
- Active comparison evidence:
  `outputs/flip_paper_comparison_archive/active_evidence/*.jsonl`.
- Money-position evidence:
  `outputs/flip_paper_position_evidence_archive/*.jsonl`.
- Pre-repair code and unit files use suffix
  `.pre_oom_repair_20260803` on server 68.

## Verification

- Local: `4512 passed, 21 skipped, 178 subtests passed`.
- Profile: 42 flip/memory tests passed, including migration recovery,
  comparison totals, decision passports, compact city cards, and cursor tests.
- Server 68 cycle 1 after hot-state repair: exit 0, 41.655 CPU seconds,
  768 MB peak, no swap.
- Server 68 cycle 2 with sequential book batches: exit 0, 39.635 CPU seconds,
  662.4 MB peak. State written atomically and reduced to 93,746,533 bytes.
- Compact learning export: 6,326,939 bytes for 4,199 positions.
- City board: exit 0, 0.484 CPU seconds, 4,199 positions and 424
  learning-ready cases.
- Server 68: zero failed units; global and US ladder captures, v11 shadow,
  v11 forward report, and project accounting were fresh during acceptance.
- Server 174: zero failed units; collector and both read-only observers active.
- Server and canonical SHA-256 hashes matched for all deployed repair files.

## Forward observation status

At `2026-08-03T09:51:42Z`, frozen v11 had one active position and zero
officially settled eligible positions. The acceptance target remains 20 new
official closes across at least three days. This repair is accepted as a
runtime/OOM repair only; it is not evidence of model profitability and does
not complete the project goal.
