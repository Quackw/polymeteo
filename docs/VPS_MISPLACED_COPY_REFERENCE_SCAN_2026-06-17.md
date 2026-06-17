# VPS Misplaced Copy Reference Scan 2026-06-17

Status: read-only VPS reference scan. No VPS files were deleted, moved,
renamed, copied, overwritten, staged, or committed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed the five previously identified misplaced server paths:

```text
weather_brain_strict_paper_signal_board.py
test_weather_brain_strict_paper_signal_board.py
temperature_core_audit_board.py
scripts/test_weather_brain_go_no_go_control_board.py
scripts/test_weather_brain_paper_trade_simulator.py
```

Expected canonical paths:

```text
scripts/weather_brain_strict_paper_signal_board.py
tests/test_weather_brain_strict_paper_signal_board.py
scripts/temperature_core_audit_board.py
tests/test_weather_brain_go_no_go_control_board.py
tests/test_weather_brain_paper_trade_simulator.py
```

## Reference Scan Result

Fresh VPS reference scan found no active references to the misplaced paths in
tracked repo files, systemd unit files, systemd timer files, or cron paths.

Observed references point at canonical paths:

```text
scripts/thermal_core_live_micro_runner.sh
  run_py scripts/temperature_core_audit_board.py
  run_py scripts/weather_brain_strict_paper_signal_board.py
```

No systemd or cron reference was found for:

```text
weather_brain_strict_paper_signal_board.py
test_weather_brain_strict_paper_signal_board.py
temperature_core_audit_board.py
scripts/test_weather_brain_go_no_go_control_board.py
scripts/test_weather_brain_paper_trade_simulator.py
```

## Hash Recheck Result

The fresh hash recheck did **not** confirm the earlier byte-identical
classification. All five misplaced paths currently differ from their canonical
counterparts on the VPS:

```text
weather_brain_strict_paper_signal_board.py
  != scripts/weather_brain_strict_paper_signal_board.py

test_weather_brain_strict_paper_signal_board.py
  != tests/test_weather_brain_strict_paper_signal_board.py

temperature_core_audit_board.py
  != scripts/temperature_core_audit_board.py

scripts/test_weather_brain_go_no_go_control_board.py
  != tests/test_weather_brain_go_no_go_control_board.py

scripts/test_weather_brain_paper_trade_simulator.py
  != tests/test_weather_brain_paper_trade_simulator.py
```

Fresh comparison summary:

```text
weather_brain_strict_paper_signal_board.py
  lines 479 vs 915; similarity 0.1994

test_weather_brain_strict_paper_signal_board.py
  lines 209 vs 863; similarity 0.3862

temperature_core_audit_board.py
  lines 488 vs 618; similarity 0.8644

scripts/test_weather_brain_go_no_go_control_board.py
  lines 161 vs 2726; similarity 0.1108

scripts/test_weather_brain_paper_trade_simulator.py
  lines 469 vs 1050; similarity 0.6122
```

## Decision

Previous classification as byte-identical cleanup candidates is no longer
accepted as current truth.

Current classification: misplaced divergent copies.

Cleanup decision: do not delete. These files are not active reference targets
based on the scan, but the content drift means they require pairwise diff
review before any retirement decision.

## Pairwise Review Progress

Reviewed:

```text
temperature_core_audit_board.py
weather_brain_strict_paper_signal_board.py
test_weather_brain_strict_paper_signal_board.py
scripts/test_weather_brain_go_no_go_control_board.py
scripts/test_weather_brain_paper_trade_simulator.py
```

Decision: stale misplaced root copy. The canonical
`scripts/temperature_core_audit_board.py` is active-runner referenced, newer,
and contains source conflict resolution hardening that the root misplaced copy
lacks. See:

```text
docs/VPS_TEMPERATURE_CORE_MISPLACED_COPY_REVIEW_2026-06-17.md
```

Decision: stale monolithic misplaced root copy. The canonical
`scripts/weather_brain_strict_paper_signal_board.py` is active-runner
referenced, imports the current split helper surface, reads current strict-paper
diagnostic inputs, and has focused local split-test coverage. See:

```text
docs/VPS_STRICT_PAPER_MISPLACED_COPY_REVIEW_2026-06-17.md
```

Decision: stale monolithic misplaced root test copy. It has no test function
absent from the canonical server test, and local strict-paper coverage is split
across focused test files. See:

```text
docs/VPS_STRICT_PAPER_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md
```

Decision: stale misplaced `scripts/` test copy. It has no test function absent
from the canonical server test, and local go/no-go coverage is split across
focused test files. See:

```text
docs/VPS_GO_NO_GO_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md
```

Decision: stale misplaced `scripts/` test copy. It has no test function absent
from the canonical server test, and local paper simulator coverage is split
across focused test files. A local diagnostic-label mismatch was also repaired
while verifying this lane. See:

```text
docs/VPS_PAPER_TRADE_SIMULATOR_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md
```

## Next Safe Step

All five misplaced divergent pairs in this checkpoint have been reviewed.

Next safe step:

1. re-check current VPS/runtime truth;
2. only with explicit approval, archive or remove the reviewed stale misplaced
   paths from the VPS after one final reference scan.

Only after pairwise review should any VPS cleanup command be considered, and
only with explicit approval.
