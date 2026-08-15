# Weather exact next-degree Cycle 5 — 2026-08-15

## Purpose

Cycle 5 is the clean forward-only paper cohort for the user's primary weather
edge: buy exactly the next listed degree before the settlement-authorized
maximum reaches it, while continued heating is still proven and an executable
book exists. It does not try to guess the whole day's final bucket at morning
forecast time.

## Frozen selection contract

- Target: exactly the next listed degree above the current
  settlement-authorized high-water mark.
- Phase: `BEFORE_EXPECTED_PEAK` or `EXPECTED_PEAK_WINDOW` only.
- Heating state: exact `HEATING_CONTINUES` proof.
- Settlement identity: clean `PROVEN` station high-water from the same
  immutable generation. Fast sources may describe movement but never own the
  official bucket.
- Probability floor: 15%, carried forward from the already deployed
  pre-reached observer and not tuned from Cycle 4 outcomes.
- Executability: causal timestamped market book, $1 VWAP, depth, minimum order,
  fees, spread, and slippage checks.
- One economic opportunity per station/date. Market taker and one-tick-improved
  limit are alternative execution lines and are never added together.
- `HOLD_OFFICIAL`, `TP25`, `TP50`, and `TP90` are alternative exit ledgers.
  TP exits remain unavailable until the target degree is settlement-authorized
  as reached. They are not a split-position implementation.

## Cohort and accounting boundary

- Activation boundary: `2026-08-15T06:19:14.520653+00:00`.
- Baseline generation: `1d52d2e2-2e7f-447f-a09d-045a3ec2e159`.
- The baseline was recorded as `BASELINED_NO_BACKFILL`; no historical row was
  admitted.
- Initial result at the activation boundary: 0 opportunities, 0 fills, 0
  closes, $0 invested, and $0 official PnL. The first fresh forward entry is
  recorded separately below. Profit status remains `COLLECTING`, therefore
  profitability is not proven.
- Review requires at least 20 independent official closes, at least 10
  executable pre-reprice windows, and positive official PnL after removing the
  largest positive case.
- Official settlement, realized paper TP, and open mark remain separate.
- Cycle 5 is not additive with Cycle 4, pre-reached v1, terminal receiver,
  early inertia, or other overlapping station/date/token cohorts.

## Treatment of previous cycles

Cycle 4 and PRE_REACHED_NEXT_DEGREE_FLIP v1 were not deleted. Their services
now run with `--closeout-only`: they may update marks, TP alternatives, and
official settlement for already existing paper observations, but cannot create
new entries. The first server canary reported:

- Cycle 4: `new_actions=0`, 264 active, 3,399 closed, and all 478 legacy pending
  triggers retired at the Cycle 5 cutoff.
- PRE_REACHED v1: 14 existing opportunities, `new_opportunities=0`, and entry
  mode `CLOSEOUT_ONLY_CYCLE5_CUTOFF`.

The other independent frozen research observers remain unchanged. Their PnL
must not be combined with Cycle 5.

## Runtime proof and safety

- Host: `root@68.183.9.4`, project `/opt/weather-hunt/new-chat`.
- Cycle 5 path and timer are enabled and active; its oneshot canary exited 0.
- Runtime identity audit: `PROVEN 216/216` against the server-derived frozen
  manifest.
- Final local suite after the direct-script import boundary repair:
  `5821 passed, 29 skipped, 180 subtests passed`, zero failures.
- Rollback backup:
  `/opt/weather-hunt/backups/weather-exact-next-degree-cycle5-20260815T0610Z/`.
- Root disk was 82% used with about 15 GiB free; about 2.9 GiB RAM available
  and no resource-limit increase was made.
- The observer is paper/shadow only. It has no monetary permission, sends no
  orders, changes no risk controls, and sends no Telegram messages.

## First fresh forward case

- Station/date: `LLBG|2026-08-15` (Tel Aviv).
- Signal generation: `a0c36835-91d5-4448-a4e8-b9dada73439f`.
- Signal time: `2026-08-15T06:32:32.505669+00:00`; the causal book was captured
  at `2026-08-15T06:30:37+00:00`.
- Settlement-authorized maximum: 29C, clean GREEN WU settlement-station proof.
- Target: the exact next *listed market bucket*, 31C. This is not an off-by-one
  error: Tel Aviv's lower market bucket is `<=30C`; the next listed interval is
  31C (`30.5C..31.5C`) under the nearest-integer bucket rule.
- Weather probability: 18.227783%; phase `BEFORE_EXPECTED_WINDOW`; heating
  verdict `HEATING_CONTINUES`.
- Market paper execution: filled $1 at average 1.313321 cents plus a
  $0.04934335 fee, 76.14285714 paper shares. The one-tick-improved limit was
  not placed because its 0.2-cent price was outside the frozen price band.
- Current state: target not yet settlement-authorized as reached, all TP lanes
  are waiting, and official settlement is pending. This is one executable
  paper entry, not realized profit and not an official win.

## Storage incident closed during canary

The independent dead-man found that the closed 2026-08-14 temperature-ladder
journal was still duplicated hot and projected disk use above the 92% critical
line. The existing reversible archive workflow created and restore-verified a
666,945,944-byte gzip for the 11,001,257,676-byte source (502,015 lines,
uncompressed SHA-256
`8ce5f0365beff7bbb4cb172a07be0368db16726886e6e5ad42cfd9b8f700b590`).
The first deletion was safely deferred because a reader opened the source;
the outbox was reconciled on the next pass and freed 10,334,311,732 bytes.
Root disk returned to 68% with about 25 GiB free. The dead-man then completed
two clean cycles and projected 78.79% use at the next UTC midnight.

## What this changes for profit

New paper risk is now concentrated on the exact transition the screenshots
repeatedly showed: reached maximum to the immediately next degree. This removes
the old competition between Cycle 4's broader bucket families for new entries,
without erasing their closeout evidence. It does not establish an edge yet;
the first meaningful model decision comes only from independent official closes
after the activation boundary. The LLBG entry proves the causal execution path,
not the edge or its profitability.
