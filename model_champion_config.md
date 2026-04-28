# Model Champion Config

## Champion
- Current champion is the internal Polymeteo forecast stack.
- It remains the only forecast stack used for the live decision path and live Telegram output.

## Champion inputs
- airport METAR / obs stack
- model ensemble already used by the internal forecast engine
- day-state / peak-timing logic
- source QC and reliability weighting already in the live contour

## Challengers
- `ECMWF AIFS Single`
- `ECMWF AIFS ENS`
- future candidate features or alternate max/day evaluators can also join as challengers

## Rules
- Challengers run in shadow-only mode.
- Challenger metrics can influence research, benchmarking, and Decision Lab recommendations.
- Challengers do **not** directly change live output, thresholds, guardrails, or action policy.

## Promotion discipline
- Challenger can only become policy-relevant after repeated shadow outperformance by city/regime.
- Even then, promotion must happen through policy review, not by auto-switching the champion.
