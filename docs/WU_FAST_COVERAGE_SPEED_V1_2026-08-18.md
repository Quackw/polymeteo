# Fast WU Coverage Speed v1

## Outcome

The paper-only WU observer now spends its bounded minute budget as four pinned
hot stations plus eight rotating coverage stations.  The previous allocation
was four plus four, which left the non-hot 70-station tail on an approximately
18-minute sweep while the downstream causal clock permits at most 10 minutes.

## Frozen technical boundary

- Activated at: `2026-08-18T09:04:36.072465307Z`
- Collector SHA-256:
  `dbbc42d2736c313910ee5b9ac89a0e4c6bc6711bd44ea736e5f54600446dd0b5`
- Request budget: 12 per minute, hard-capped in code and systemd
- Pinned hot stations: at most 4
- Rotating slots: 8 at the production limit
- Active targets at canary: 74
- Estimated complete sweep: 9 minute cycles

This boundary changes evidence freshness only.  It does not alter the heating
formula, remaining-gain calibration, bucket choice, execution policy, TP
policy, settlement authority, or any existing paper position.  Pre-boundary
and post-boundary latency measurements must not be pooled without the collector
identity and activation timestamp.

## Canary proof

- Backup: `.repair-backups/wu-fast-speed-v1-20260818T090500Z`
- First natural pass: 12 selected, 12 successful, about 4 seconds
- Second natural pass: 12 selected, 12 successful, rotating eight changed
- No WU service warnings or throttling
- Heating producer processed the new observations successfully
- Forward producer processed new station-jump groups successfully
- Weather gates remained enforced; non-qualified groups were rejected rather
  than promoted because collection became faster
- Safety stayed paper/shadow only; no live, orders, risk, or Telegram changes

## Verification

- Targeted coverage/runtime tests: 18 passed
- Full suite: 6007 passed, 29 skipped, 0 failed, 180 subtests passed
