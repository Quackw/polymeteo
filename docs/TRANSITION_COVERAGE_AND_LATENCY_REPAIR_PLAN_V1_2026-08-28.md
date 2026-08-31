# Transition Coverage and Latency Repair Plan V1

Date: 2026-08-28

## Goal

Return the current event-source to Transition V2 surface from `RED/BROKEN`
to a proved state without changing the Transition V2 probability model,
value policy, entry thresholds, exact-token selection, sizing, TP, owners,
paper history, PnL, live trading, orders, risk, or Telegram.

The four defects are repaired as separate releases and separate forward
boundaries. A successful delivery repair must not be used as evidence that a
new source, a cold-start model context, or Fahrenheit-range semantics are
safe for paper entry.

## Current evidence

Snapshot: `2026-08-28T11:30:41Z`, Server68.

- 102 market events checked for today and tomorrow.
- 102 exact source identities proved; 0 source identities unproved.
- 74 transition routes supported.
- 22 events explicitly unsupported: 11 US Fahrenheit-range markets over two
  dates.
- 6 events observation-only: HKO, ZSJN, and RCSS over two dates.
- 8 supported events lack prior causal model coverage: UUWW, LTFM, MPMG, and
  ZHCC over two dates.
- Source bridge delivery gaps: 0.
- Canary delivery gaps: 0.
- After boundary
  `CAUSAL_CAPTURE_DEPENDENCY_WAIT_REMOVAL_V1_20260828T073140Z`, 24 cards were
  measured and 20 exceeded the 300-second SLA.
- Fresh examples show that much of the delay occurs before a transition
  request is captured. The full ladder runs every five minutes and normally
  takes about 45-60 seconds, so blindly increasing its frequency is not an
  acceptable repair.

## Non-negotiable invariants

1. Server68 remains the sole writer for paper/economic state.
2. Server174 may publish only immutable, checksummed compute generations.
3. No shared writer and no new mutable `latest.json` hand-off.
4. Every transition remains bound to exact
   `station/local_date/reached/target/source_event_id/generation_id/token_id/book_hash`.
5. A missing identity, model context, exact token, or causal book ends as
   `NO_EVIDENCE`; no fallback source, token, day, or late book is allowed.
6. Historical paper positions and PnL are never rewritten.
7. Each repair receives tests, a new forward boundary, a narrow canary, a
   rollback point, runtime/hash closure, and post-install health proof.

## Repair 1 - causal latency (P0)

### Diagnose precisely

Add read-only stage timestamps for:

`source observation -> source received -> validated executor generation ->
Server68 pull complete -> station-day high-water visible -> trigger claimed ->
ladder start -> weather generation committed -> request -> atomic book -> card`

Report p50/p95/max and the first stage exceeding its budget. This prevents a
clock inherited from an older observation from being mistaken for local
scheduler delay.

### Repair rule

Keep one canonical writer. The source-first trigger may request the existing
ladder, but it must persist a pending immutable claim when the ladder is
already active. Completion must consume every newer high-water claim exactly
once. Do not start another ladder process and do not shorten all research
timers.

If the full 1,760-token capture is the measured bottleneck, introduce a narrow
causal capture path for only the exact event and exact-next token, while the
full ladder remains the audit snapshot. The narrow result must use the same
book validation and identity contract and must not write paper/PnL directly.

### Acceptance

- 0 delivery gaps.
- 0 duplicate requests for the same transition identity.
- At least two new natural transitions after the new boundary.
- Each has `source_first_seen -> request -> atomic book -> card <= 300s`.
- p95 stage timings are present; no clock is later than the decision.
- Paper state before/after installation is unchanged except for natural
  post-boundary activity.

## Repair 2 - provider-specific observation-only routes (P1)

Treat each provider separately; do not route all three through NOAA code.

- Hong Kong: prove whether the event contract requires the HKO daily source.
  Do not substitute airport station VHHH merely because it is available.
- Jinan ZSJN and Taipei RCSS: prove the current WU event contract, exact
  station identity, local-day boundary, units, rounding, and revision rules.
- Compare 20-50 recent observations with available independent alternatives.
  Alternatives remain shadow and cannot silently become authoritative.

Only after source identity and bucket semantics are proved, implement a
provider adapter that emits the same immutable reached-event contract consumed
by the bridge. Provider adapters may not write bridge or paper state.

### Acceptance

- One writer per provider state and one writer for transition requests.
- Repeated observation is deduplicated; a new reached step creates a new
  request.
- Two natural provider-specific canaries per provider, or the route remains
  honestly `OBSERVATION_ONLY`.
- No source substitution and no historical entry/PnL reconstruction.

## Repair 3 - missing model context (P1)

Affected stations: UUWW, LTFM, MPMG, ZHCC.

Do not fabricate or silently borrow a neighbouring station profile. Build a
versioned research-only context from canonical station history, document
sample size and date coverage, and run it beside the frozen strict model.
Check for station/date leakage and compare FULL versus SIMPLIFIED outputs.

Activation into paper eligibility requires a separate reviewed boundary. Until
then, these stations may produce source, reached, atomic and cold-start
research cards but must end `NO_PRIOR_CAUSAL_STATION_DAYS` for economic entry.

### Acceptance

- Exact station history identity and immutable profile hash.
- No future-day leakage.
- Deterministic outputs in focused and full tests.
- Explicit approval boundary before any paper influence.

## Repair 4 - Fahrenheit range semantics (P2)

The 11 US markets are ranges, not Celsius exact-next markets. Do not convert
`X C -> X+1 C` or reuse exact-bucket settlement logic.

Implement a separate market-contract layer that explicitly distinguishes:

- exact bucket;
- bounded range;
- `X or below`;
- `X or above`.

For a Fahrenheit observation, derive the next relevant market bucket from the
published contract boundaries and rounding rules. Selection must bind to the
exact token representing that range; price cannot choose the bucket.

Start as shadow-only. Add regression tests for boundary values, two-degree
ranges, negative temperatures, unit conversion, exact token identity, and
settlement winner semantics. Only a later forward boundary may authorize paper
entries.

### Acceptance

- All 11 US events classified by their actual contract type.
- No adjacent-token or threshold/exact settlement confusion.
- Two natural range canaries reach card-level with causal books and zero
  mutations before considering paper activation.

## Release order

1. Instrument and repair causal latency only.
2. Prove GREEN latency on new natural cases.
3. Add provider-specific routes one provider at a time.
4. Build research-only contexts for the four cold-start stations.
5. Add Fahrenheit-range support in shadow, then make a separate paper decision.

At every step rerun focused tests, the full suite, runtime identity, topology,
`systemctl --failed`, transition fleet health, paper evidence health, and
paper-state hashes. A failure rolls back only that release.

## Final definition of done

The fleet report may be called `GREEN` only when all current event contracts
are supported and the natural post-boundary latency SLA is proved. Until
Fahrenheit and provider-specific routes are activated, a successful latency
repair should result in `AMBER/NEEDS_COVERAGE`, not a falsely green report.

