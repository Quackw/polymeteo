# Weather Reprice Strategy Lab v1 — Forward Freeze

## Frozen scope

- Cohort: `weather_reprice_strategy_lab_v1`
- Forward activation boundary: `2026-08-10T18:16:41.459497+00:00`
- Contract canonical SHA-256:
  `c014c8a8f6cdb38f67b19814a7f2f47c76227eeaf559af823eb766bb52f7e3ed`
- Contract file SHA-256:
  `8d424bd37436f948f417a3d7f77ba0896f39e6a8b5c77d061e9bcbf90a3f40b3`
- Builder SHA-256:
  `8a6f1b09a70f76f5114a2de287d21937ce523cc2e4df45df28e306cb877eda49`
- Canonical runtime manifest:
  `polymeteo-weather-reprice-strategy-lab-v1-portfolio-truth-lifecycle-budget-20260811`
- Runtime identity manifest:
  `server68-weather-reprice-strategy-lab-v1-portfolio-truth-lifecycle-budget-20260811`

The 2026-08-11 builder-only repair makes a missing full exit bid fill
`NO_EVIDENCE` instead of attempting to convert a missing PnL to `float`. It
does not change the frozen entry formula, signal families, thresholds, fees,
exit target, activation boundary, or existing positions.

The later 2026-08-11 portfolio-truth repair also leaves those frozen inputs
unchanged. It adds fresh executable open marks, missing-mark counts, deployed
paper capital, realized-plus-marked subset PnL, largest-positive-case
sensitivity, and an explicit warning that REPRICE closed W/L is take-profit
selected rather than weather accuracy. A missing or stale mark is never
silently counted as zero.

The persisted state stores the canonical contract hash and fails closed if the
contract changes. Any future formula, threshold, signal, fee, or exit-policy
change requires a new prospective cohort and a new activation boundary; this
v1 state must not be rewritten.

## Freeze proof

- The current repair reproof passed 261 related producer, source, calibration,
  atomic, timing, lifecycle, topology, systemd, and lab tests.
- Runtime topology on server68 reported 85 active units, all `PROVEN`, with no
  canonical entrypoint mismatch and no failed unit.
- Installed lab source/config/systemd/tmpfiles and manifests matched their
  frozen hashes.
- Three post-activation atomic generations were consumed successfully. The
  final observed generation was
  `9b8e5d08-8f6b-4942-83ab-1b353f68f73c`.
- One KDAL `STATION_JUMP_LAG` entry group opened two comparison positions:
  `REPRICE_TP25` and `HOLD_OFFICIAL`. Repeated generations did not duplicate
  the entry group.
- Six temporarily non-executable triggers remained pending instead of being
  discarded.
- Telegram, orders, live permission, risk settings, and server174 were not
  changed by this lab deployment.

## 2026-08-11 portfolio truth snapshot

- 116 non-additive entry groups; 208 active comparison positions and 24
  closed positions.
- `REPRICE_TP25`: realized `+$9.98234595`; 62/100 active positions had a
  fresh fully executable mark totaling `-$40.15487027`; realized plus that
  marked subset was `-$30.17252432`; without the largest positive case it was
  `-$41.42313575`; 38 active positions remained unmarked.
- `HOLD_OFFICIAL`: eight official closes, all losses, realized `-$8.39376`;
  69/108 active positions had a fresh executable mark totaling
  `+$103.12285878`, but the marked-subset result without one largest positive
  case was `-$46.32856836`; 39 active positions remained unmarked.
- Therefore neither exit policy is promoted and `profit_proven` remains
  `false`. Positive closed-only or concentrated marked headlines must not be
  presented as portfolio profitability.

## Evidence boundary

This freezes implementation and forward collection, not profitability. At
freeze time there were zero official closes. Promotion remains unauthorized
until each line satisfies the acceptance contract, including 20 closes, three
independent local dates, and positive PnL without the best case.

## Prospective signal expansion v3 — 2026-08-11

The original five-family freeze above remains historical evidence and is not
rewritten. A separate migration adds three forward-only families:
`RUN_CONSENSUS_PERSISTENCE`, `REMAINING_HEAT_BUDGET`, and
`ADJACENT_EXCLUSION`. Crossed with the same five exit policies, the lab now has
40 non-additive comparison lanes.

The migration preserves every old position, action, evaluation, observation,
close and PnL. It stores a new `signal_family_expansion_boundary_utc`; only
atomic generations captured strictly after that boundary may create one of the
three new signals. The first two are exact-YES weather/model hypotheses. The
third is an exact-NO adjacent-bucket hypothesis with its own token, book,
minimum size, fees, settlement and exit marks. None has monetary, Telegram,
live, order or risk authority.

This section freezes the experimental design, not a profitable conclusion.
Each of the 15 new signal/exit lanes starts with `NO_EVIDENCE` and must satisfy
the same 20-close, three-date and ex-best acceptance contract independently.

## Deployed 40-line freeze — 2026-08-11

- Server68 prospective expansion boundary:
  `2026-08-11T15:16:23.440103+00:00`.
- Builder SHA-256:
  `eb8116c6453492397e6f2829727a0c90a788f69051f38d3ac05848f941406ba9`.
- Contract SHA-256:
  `c1dc9852fc0c59ba70f8e64dd30d56d99462c4e50aec6c0b9e2253bba47a4118`.
- Canonical manifest SHA-256:
  `556bfa94fdd691286af22999620f204506b040d3e58a8a45b9ce5310df56c317`.
- Runtime identity manifest SHA-256:
  `f8e8b5bfa82d5d473b03a9f712209bb4dd1f42e12b2bcd91f756c39ae3806a2a`.
- Runtime identity audit: 144/144 entries `PROVEN`, zero hash mismatch.
- Pre-migration and post-migration active positions, closed positions, pending
  triggers, evaluations and seen-trigger sets were value-identical. The only
  migration additions were the v3 signal epoch, prospective boundary and the
  eight-family declaration.
- Four distinct post-boundary atomic generations were consumed without
  duplicate entry groups: `54481884-0190-4a48-8522-314d50f6ab48`,
  `c32a6462-5c29-4fa1-b346-1febdf088f8b`, and
  `67b9fa01-25e6-448f-9d7e-da80fb64827a`, followed by
  `206094e1-7341-4619-8bdd-03d0a4fc0999`.
- The first new-family paper entry group was KLAX 74F YES under
  `REMAINING_HEAT_BUDGET`, average executable ask 2.2 cents. Its five rows are
  exit-policy comparisons of one entry, not five additive bets.
- Current freeze snapshot: 167 non-additive entry groups, 348 active paper
  positions, 55 historical closes, 34 pending triggers, 40 comparison lanes,
  and `profit_proven=false`.

The supporting server repair is also frozen with the lab: next-degree and
compact execution readers now stream and release consumed page cache instead
of retaining an unbounded book backlog. Exact server catch-up canaries completed
at 29.4 MiB/0 swap and 97.3 MiB/0 swap respectively; their following steady
cycles completed in two and eight wall seconds. Settlement refresh completed
at 175.4 MiB/0 swap. The full repository verification passed 5,604 tests,
21 declared skips and 179 subtests. No Telegram, order, live or risk authority
was added.

## Deployed architecture repair v5 — 2026-08-11

- Builder SHA-256:
  `09486a94865884b93d604bb4d1e7c4fe65dae955911672affe852e4ea37a3dad`.
- Contract file SHA-256:
  `403ec342e6cd6231f0bd4d9c5a67e10b52244a75f118b7e3d1b864e4abe3e0e4`.
- Canonical manifest SHA-256:
  `7a0bda9630837d7e90297a4f8312b47f036f133e8fd1b9e21e025ee7348dd1cc`.
- Runtime identity manifest SHA-256:
  `b806982f55696d7a3536bd22ddd74d196bb573c945c4606de225fa8084a7dc3b`.
- Prospective `persistent_value_expansion_boundary_utc`:
  `2026-08-11T19:50:20.944959+00:00`.
- The earlier v4 price-recheck boundary remained
  `2026-08-11T17:44:01.685257+00:00`.

The v4→v5 migration was first executed against an isolated copy of the exact
server state and then against production paper state while both lab triggers
were stopped. Canonical hashes for active positions, closed positions, pending
triggers, evaluations, seen triggers and last event contexts were identical
before and after migration. The recoverable pre-v5 backup is
`/opt/weather-hunt/new-chat/backups/weather_reprice_v5_pre_20260811T1948Z`.

Runtime identity is `PROVEN` for 144/144 entries under manifest
`server68-weather-reprice-cross-bucket-persistent-value-v5-20260811`.
Two natural post-boundary atomic generations were consumed successfully:
`bd8f092c-60c4-4779-88bb-dbc5d05f6118` and
`bf823c87-eeaf-4fe5-baaf-6ea36bba9816`. The resulting v5 cohort had 19 unique
token groups; every token had exactly five exit-policy rows, no station-day had
more than two tokens, and the minimum selected calibrated probability was
`0.19525613`, above the frozen 15% floor. There were no failed units; lab,
ladder and atomic timers were active. The final sampled host state was 85% disk,
about 3.3 GiB available memory and load average 0.98/1.29/1.57.

The KLAX-shaped negative path is proved by a direct adversarial reproduction:
simultaneous collapse of the candidate bid and surge of the adjacent hotter bid
without causal source confirmation creates
`cross_bucket_source_race_unresolved` and zero paper actions. The same
transition after causal source confirmation remains eligible. Neither natural
canary generation happened to contain that race, so runtime observation of the
negative branch remains future evidence rather than a deployment prerequisite.

Local verification after the repair: 5,627 passed, 21 declared skips, 179
subtests passed. The new cohort remains paper/shadow only with
`decision_influence=false`; orders, Telegram, live and risk are unchanged.
This deployment freezes architecture and forward collection, not profitability.
