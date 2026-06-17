# VPS Temperature Core Misplaced Copy Review 2026-06-17

Status: read-only pairwise diff review. No VPS files were deleted, moved,
renamed, copied, overwritten, staged, or committed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed VPS pair:

```text
temperature_core_audit_board.py
scripts/temperature_core_audit_board.py
```

Fresh hashes:

```text
temperature_core_audit_board.py
  c5b9e81c5bd966f4a5481c3b00de4ac05f5327969c807cafd2cbe5cf8079216a

scripts/temperature_core_audit_board.py
  81439a86b54bd56625fd3b49cedb5424928ad0706daba3ad19e57dfe6f2f6042
```

Fresh comparison:

```text
root misplaced copy: 488 lines
canonical script: 618 lines
similarity: 0.8644
```

## Reference Status

The active VPS runner references the canonical path:

```text
scripts/thermal_core_live_micro_runner.sh
  run_py scripts/temperature_core_audit_board.py
```

No tracked repo, systemd, or cron reference was found for:

```text
temperature_core_audit_board.py
```

## Diff Review

The root misplaced copy has no function that is absent from the canonical
script.

The canonical script has these functions that are missing from the misplaced
copy:

```text
choose_normalized_source
is_hard_gate
normalized_source_value
```

The canonical script also adds:

- `SOURCE_CONFLICT_RESOLUTION_JSON`;
- source conflict resolution input loading;
- source response vs source resolution normalization;
- non-hard source gate handling;
- stale repair-lane suppression when the normalized gate is advisory/clear;
- source-role and settlement-reference fields in the output;
- generated-time parsing for day-state bridge logic.

Interpretation: the canonical `scripts/` file is newer and carries source
resolution hardening that the misplaced root copy does not have.

## Local Verification

Focused local verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_temperature_core_audit_board.py \
  tests/test_temperature_core_audit_board_source_resolution.py
```

Result:

```text
13 passed in 0.17s
```

## Decision

Classification: stale misplaced root copy.

Copy-back decision: do not copy the root misplaced file into the local branch.

Cleanup decision: do not delete from the VPS automatically. It can become a
future cleanup candidate after explicit approval, because the active runner uses
the canonical `scripts/` path and the misplaced copy lacks newer source
resolution hardening.

## Next Safe Step

Continue pairwise review with:

```text
weather_brain_strict_paper_signal_board.py
scripts/weather_brain_strict_paper_signal_board.py
```
