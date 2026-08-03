# Paper evidence health contract

The daily `PAPER_EVIDENCE_HEALTH.json` is read-only.  It follows evidence from
official weather facts through one atomic four-book generation, entry,
replacement, official settlement and PnL.  Every invariant is `PROVEN`,
`NO_EVIDENCE`, or `BROKEN`; there is no implicit green result.

| Invariant | Automatic evidence | Failure meaning |
|---|---|---|
| Weather → book | same atomic generation with weather and current YES/NO/+1/+2 | source/book proof missing |
| v12 four-way shadow | current YES, current NO, +1 YES and +2 YES retained with an atomic generation id | comparison missing or not tied to a generation |
| v12 promotion | causal replay plus 20 new official closures before a separate paper version | deliberately `NO_EVIDENCE` while v12 remains shadow-only |
| Book → entry | fresh (<5 min) timed quote, ask/depth | quote stale, untimed, or incomplete |
| Replacement | real exit bid + new ask/depth/spread/fee record | no completed evidence; missing bid stays explicit |
| Official outcome → PnL | settlement cache and forward accounting | no newly official closed position |
| Safety | paper-only declaration | Telegram/orders/live/risk boundary changed |
| Change gate | formula frozen; new logic shadow then replay then forward paper | missing or changed gate proof |

`NO_EVIDENCE` is an honest collection state, not a failed observation and not a
new blocking filter.  It must not be read as profitability proof.  Blind spots
remain: upstream provider can publish a wrong value, visible depth can vanish
between polls, and an unseen future regime can invalidate a calibrated model.

New logic follows: shadow observation → reproducible causally-timed replay →
comparison against frozen controls → a new paper version.  No step grants live
authority.
