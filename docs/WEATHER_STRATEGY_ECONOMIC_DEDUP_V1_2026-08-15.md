# Weather strategy economic dedup v1

This report prevents overlapping paper strategies and alternative execution or
exit ledgers from being presented as additive profit.

The physical risk identity is `station | local_date | token_id`. Each strategy
is first deduplicated internally. Market and limit policies select one economic
entry by frozen precedence, and Cycle 4 alternative lanes select the earliest
causal entry for the physical risk. Cross-strategy ownership then uses the
earliest causal entry timestamp, followed by fixed source precedence only as a
tie-breaker. The rule does not inspect PnL when choosing an owner.

The consolidated PnL includes official hold outcomes only. Realized paper TP
and open mark are deliberately excluded and remain visible only in their owning
strategy reports. The report shows invested capital, official pending/closed,
largest positive case, and official PnL without that case. It also exposes every
excluded alternative and every cross-strategy overlap group.

This is a reporting observer. It is paper/shadow-only, has no network, and
cannot change decisions, orders, live trading, risk, or Telegram.
