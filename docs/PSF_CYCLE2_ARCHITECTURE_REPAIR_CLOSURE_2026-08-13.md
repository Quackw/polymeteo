# PSF cycle-2 architecture repair closure — 2026-08-13

## Scope

This closure separates screenshot-derived learning from trading authority.  The
50 registered screenshot/control cases remain training and regression inputs;
none of them is converted retrospectively into a paper entry.  Live trading,
orders, Telegram trading actions and risk changes remain disabled.

## Repeated failures found by PSF

The cycle-2 screenshots did not reveal one isolated bug.  They repeatedly
exposed five architectural gaps:

1. **Source authority and station coverage** — Panama was absent; Warsaw,
   Chongqing, Singapore and other cases exposed fast-source versus
   settlement-source conflicts or stale receipts.
2. **Central receiver omission** — the system often preferred a cheap upper
   tail while the reached or modal bucket was the physically relevant choice
   (Toronto, San Francisco, Chicago, Cape Town, Helsinki, Qingdao).
3. **Unconditional hotter-tail bias** — one-more-degree probability was used
   without proving continued heating (New York, Chengdu, Tokyo, Shanghai).
4. **Execution mismatch** — a valid direction could be lost at the fixed-$1
   minimum-order boundary even though a bounded minimum-share order was
   executable (Toronto, Chengdu, Ankara).
5. **Lifecycle/source staleness** — old timing or old source state could open a
   later contradictory position (Shanghai, Singapore, Los Angeles, Warsaw).

## Repairs active after cycle 2

- `weather_source_authority_audit_v1` binds every event to the exact settlement
  station and makes the settlement-aligned receipt the only bucket authority.
  Fast weather remains diagnostic and cannot silently substitute a station.
- `weather_architecture_repair_shadow_v1` prospectively evaluates three
  separate hypotheses: `CENTRAL_RECEIVER`, `CONDITIONAL_OVERSHOOT` and
  `ADAPTIVE_MINIMUM_RECEIVER`.
- Every hypothesis is fail-closed on missing timing, stale or conflicting
  source authority, non-causal clocks, generation mismatch, non-positive
  after-cost edge, insufficient depth or exchange minimum-size failure.
- The observer is non-monetary: `decision_influence=false`, `orders_sent=false`,
  `telegram_sent=false`, `live_changed=false`, `risk_changed=false`.
- Its hot idempotency index is bounded to 50,000 observation IDs.  New IDs are
  retained in insertion order and malformed state fails closed.

## PSF integrity repair v4

The next prospective boundary closes the four gaps exposed by Wuhan, Manila,
Shanghai, Guangzhou and Shenzhen without rewriting the frozen cycle-2 result:

- every direct `OPEN_PAPER` writer is held inside an explicit source-authority
  closure.  The 55-line reprice laboratory consumes the exact-generation
  `weather_source_authority_audit_v1`; the isolated station-jump lifecycle may
  consume only its sealed, consumer-revalidated causal receipt;
- `OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC` records the physically reached
  bucket and an executable book when present, but always remains
  `decision_influence=false`, `monetary_permission=false` and cannot replace
  the settlement-authorized bucket;
- an executable reached-bucket diagnostic is added to the next settlement
  receipt priority queue.  It improves evidence collection, not probability
  authority, and the five-minute causal receipt limit is unchanged;
- the laboratory now permits only one active entry group per physical
  station/date/bucket across signal families and sides.  Existing historical
  positions are preserved; the rule applies only after the new activation
  boundary.

The 50-case registry replay is evidence-graded: the registry schema and all
case identities are validated, generic failure contracts are exercised in
code, and cases without reconstructable causal books remain `NO_EVIDENCE`
rather than being converted into hindsight wins.

## Fresh forward result

The first natural generation after the bounded-state deployment produced 240
observations: 80 per family.  All 240 were `NO_EVIDENCE`, not runtime failures.
The next independent generation produced five `PROVEN` shadow observations:
`ADAPTIVE_MINIMUM_RECEIVER` for LTFM 27C and UUWW 13C,
`CENTRAL_RECEIVER` for UUWW 13C and ZUCK 35C, and
`ADAPTIVE_MINIMUM_RECEIVER` for ZUCK 35C.  They remain non-monetary and need
official forward closeouts; their existence proves that the architecture is
not stuck behind an all-reject filter.  A later natural generation retained
three currently executable observations (LTFM 27C and the two UUWW 13C lanes)
and correctly withdrew the two ZUCK observations when their current proof no
longer passed.

The official cycle-2 HOLD truth is deliberately reported separately: 288
entries, 252 official closes, 15 wins, 237 losses, -14.09930193 USD, 36 pending
settlements, and -106.38317526 USD when the largest positive case is removed.
Thus no strategy has been promoted and the gates were not loosened to rescue
the historical result.

## Explicit non-changes

- The frozen cycle-2 formulas were not rewritten from screenshot hindsight.
- The physical lower-bucket `NO` idea from Cape Town remains a future
  hypothesis until it repeats prospectively; it is not silently added as a
  fourth strategy.
- City/station failures stay visible as `BROKEN` or `NO_EVIDENCE`; they are not
  replaced with a nearby airport.

## Acceptance checks

- screenshot registry: 50 cases, schema valid;
- focused source/architecture/registry suite: green;
- combined cycle-2 repair closure suite: 180 tests passed;
- server68 natural canary: 240 observations, state about 3 MB, 43,642 IDs under
  the 50,000 cap;
- frozen runtime identity after the v4 deployment: 164/164 entries `PROVEN`;
- two independent natural v4 generations reached atomic, source authority,
  architecture and the reprice laboratory with one exact generation ID per
  chain; no new monetary action or conflicting physical-bucket exposure was
  created;
- laboratory state after migration: about 25 MB hot JSON plus a 51 MB durable
  SQLite archive, with no new kernel OOM after deployment;
- server68 disk reduced to about 77.2% after verified archive/off-host transfer;
- dead-man actual and midnight projection both returned to `PROVEN` (projected
  87.85%, below the 88% warning threshold) and the incident recovered after
  two clean cycles;
- runtime safety remains paper/shadow only.

Profitability is a separate pending claim.  It can be promoted only after
independent official closeouts show positive after-cost results without relying
on one exceptional winner.
