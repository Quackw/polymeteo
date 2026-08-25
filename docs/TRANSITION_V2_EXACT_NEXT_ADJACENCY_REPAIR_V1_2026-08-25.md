# Transition V2 exact-next adjacency repair v1

## Result

The natural-paper path now accepts a Transition V2 target only when the
market bucket contains `reached + 1` in the market's native unit. A missing
adjacent market fails closed with `EXACT_NEXT_MARKET_MISSING`; probability is
never transferred to the nearest available non-adjacent bucket.

Activation boundary:
`TRANSITION_V2_EXACT_NEXT_ADJACENCY_V1_20260825T092609Z` at
`2026-08-25T09:26:09Z`.

## Root cause

Generation, token and causal-book identity were strict, but the downstream
bridge did not prove the numerical meaning of the token. Consequently a valid
book for a non-adjacent bucket could receive the one-native-degree P(next).
Amsterdam EHAM reached `17°C`, while `YES21°C` was treated as exact-next.

## Repair

- A shared fail-closed semantic validator checks native-unit adjacency from
  immutable bucket bounds, with a label fallback for legacy fixtures.
- Dataset, Canary 1 and natural-paper bridge all enforce the same rule.
- No nearest/later/token-neighbour fallback exists.
- The system report separates historical semantic mismatches from strategy
  proof without modifying paper state or lifecycle.
- Explicit warm-up clock was not added as an eligibility gate: that would be a
  separate strategy change, while this repair is identity-only.

## Historical audit

Archive audit found `256` historical PROVEN cards and `13/40` current paper
positions with a non-adjacent target. They are frozen in
`transition_v2_paper_proof_exclusions_v1.json` as diagnostic rows. No position,
receipt, TP, mark or settlement was rewritten.

Proof-accounting view at activation:

- included: `27` positions; realized paper TP `+$27.50301196386`; `6` open
  marks `-$5.29716064`; official settlements `0`;
- excluded diagnostic: `13` positions; realized paper TP `+$3.18459`; one
  open mark `-$1.03292428571`; official settlements `0`.

These are separate paper observations. Open marks and realized TP are not
official profit.

## Runtime proof

- Git commit: `0757c277` (pushed).
- Backup:
  `/opt/weather-hunt/backups/transition-v2-exact-next-adjacency-v1-20260825T092445Z`.
- Server semantic canary: EHAM `17→21` returns
  `EXACT_NEXT_MARKET_MISSING` and no candidate.
- First installed bridge run: owners/positions `40/40` unchanged, new entries
  `0`, live mutations `0`; three newly observed cards were existing
  station-day owners.
- Runtime identity: `239/239 PROVEN`.
- Runtime topology: canonical entrypoints `121/121` matched; shared write
  targets `0`. Overall topology remained `NO_EVIDENCE` only because the
  pre-existing `weather-hunt-healthcheck.service` downstream alarm was already
  failed before this repair; it is a separate health task.
- Bridge path and timer are active again.

## Tests and safety

- Targeted transition and manifest suite: `93 passed` before the boundary
  metadata addition; boundary/manifest closure was rechecked afterwards.
- Full suite for the implementation: `6139 passed`, `29 skipped`, `180`
  subtests, failures `0`.
- FULL/SIMPLIFIED formulas, selection thresholds, sizing, TP and owner policy
  did not change.
- Existing positions and PnL state were not rewritten.
- Live trading, orders, production risk and Telegram remain off.

## Verdict

`EXACT_NEXT_ADJACENCY_REPAIRED_CAUSALLY`

