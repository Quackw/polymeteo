# PRE_REACHED_NEXT_DEGREE_FLIP shadow v1 — 2026-08-14

## Purpose

This is a new forward-only paper/shadow cohort for the recurring case where
the settlement-authorized maximum is still one listed degree below the bucket
that may become the next leader. It does not change or backfill Cycle 4 and it
does not change the terminal reached-bucket receiver.

## Frozen entry rule

An opportunity exists only when all of the following are true in one causal
generation:

- the architecture signal is `CONDITIONAL_OVERSHOOT`;
- the phase is `BEFORE_EXPECTED_WINDOW` or `EXPECTED_PEAK_WINDOW`;
- fifth-layer evidence says `HEATING_CONTINUES`;
- settlement authority is green and conflict-free;
- the target is exactly the next listed bucket above the authorized current
  maximum, not an arbitrary upper-tail bucket;
- weather probability is at least 15%;
- the observed entry is between 0.5c and 20c;
- the atomic book can execute the complete fixed $1 stake.

Only one economic opportunity per station/date is allowed. Market and limit
execution are alternative paper policies. The limit policy improves one tick
and counts a fill only after a later strict ask trade-through with sufficient
visible depth within 900 seconds.

## Exit rule

TP25/50/90 cannot activate before the settlement-authorized maximum reaches
the target bucket. Each TP requires full executable bid depth and is an
alternative exit lane. Official settlement hold is reported separately.

## Accounting boundary

- This cohort is not additive with Cycle 4 or
  `terminal_reached_receiver_shadow_v1`.
- Market versus limit capital is not summed.
- TP25/50/90 versus official hold is not summed.
- Reports separate invested capital, realized paper TP, open mark, official
  settlement, non-markable positions, largest-winner concentration, and
  result without the largest winner.
- Review requires at least 20 independent official closes. No model promotion
  is permitted by this observer.

## Safety and evidence status

The observer is paper/shadow only, has no network access under systemd, and
cannot access SSH credentials or the executor environment. It sends no orders,
Telegram messages, or risk/live changes.

Implementation behavior is covered by deterministic tests. Profitability is
not proven until fresh post-activation opportunities and independent official
closes accumulate.

## Deployment proof

- Server activation boundary: `2026-08-14T14:01:14.831224+00:00`.
- The baseline generation was recorded without backfill and with zero entries.
- A real partial upstream refresh exposed an atomic/architecture generation
  race. The observer was repaired to record
  `WAITING_FOR_ALIGNED_GENERATION`, preserve the last processed generation,
  create no candidate, and exit successfully until both causal inputs align.
- The first aligned post-boundary generation was
  `3b682fc0-9d9a-43b9-b8b2-6715f447ed3e`. It examined 80 conditional
  overshoot rows and created zero opportunities: 48 lacked proven continuing
  heating, 24 were outside the allowed phase, 7 lacked clean settlement
  authority, and 1 was below the probability floor.
- Runtime identity audit after deployment was `PROVEN 192/192`; path and timer
  were active. Server rollback manifests are in
  `/opt/weather-hunt/new-chat/backups/pre_reached_next_degree_flip_v1_20260814T1402Z/`.
- Final local suite: `5784 passed, 29 skipped, 180 subtests passed`, zero
  failures. This proves implementation and deployment integrity, not profit.
