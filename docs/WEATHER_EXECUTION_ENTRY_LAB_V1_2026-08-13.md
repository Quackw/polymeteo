# Weather execution entry lab v1

This cohort compares execution mechanics after the frozen v2 selector. It does
not change weather probabilities, selector gates, live trading, risk, orders,
or Telegram.

The three non-additive paper policies use the same selected exposure and a
fixed $10 intended stake:

- `TAKER_NOW`: immediate full ask sweep with the canonical 5% fee formula.
- `MAKER_JOIN_BID`: one post-only limit at the observed best bid.
- `LIMIT_LADDER`: three post-only tranches at best bid, best bid plus one tick,
  and a post-only midpoint.

Maker fills are deliberately conservative. A later book must trade strictly
through the limit. Visible snapshots do not prove traded volume or exact queue
position, so touching the price is never a fill. The frozen visible queue is
retained for diagnostics rather than used as fabricated execution proof. Resting
orders expire after 180 seconds and cancel when the frozen model probability
drifts by more than five percentage points or official settlement arrives.

All filled entries are marked against a full executable bid sweep. When no
buyer exists, the mark is a full conservative loss of entry cash rather than
`NO_EVIDENCE`. Official PnL is reported separately, including PnL without the
largest winner. Maker fees remain conservatively charged as taker fees until an
exchange maker-fee/rebate schedule is independently proven.

The cohort must be initialized explicitly so every existing selector row is
seeded and no historical signal can be replayed. It is eligible for promotion
only after prospective official closes show fill rate, after-cost PnL, missed
winners, adverse selection, and concentration by policy.
