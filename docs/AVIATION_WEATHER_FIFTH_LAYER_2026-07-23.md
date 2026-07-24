# Aviation Weather Fifth Layer

This is a market-free, paper/shadow-only physical decision layer. It does not
send Telegram messages, place orders, change risk, or alter live flags.

For each contemporaneous weather snapshot it emits one of:

- `HEATING_CONTINUES`
- `HEATING_LIMITED`
- `COOLING_STARTED`
- `UNCERTAIN`

The decision is split into temperature trajectory, surface energy,
moisture, convection/precipitation, mixing/advection, remaining gain, and
source-quality evidence. Hard physical blocks cannot be cancelled by a high
average score. Missing variables are recorded explicitly.

Runtime artifacts:

- `outputs/aviation_weather_fifth_layer_prospective/state.json`
- `outputs/aviation_weather_fifth_layer_prospective/journal.jsonl`
- `outputs/aviation_weather_fifth_layer_prospective/report.json`

The prospective cohort initializes at the current input EOF. Replay cases are
diagnostic only and never count toward prospective evidence. The fifth layer
remains advisory until it has at least 20 new independent closed comparisons
against the unchanged degree-transition paper contract.

The first runtime diagnostic cohort remains preserved under
`outputs/aviation_weather_shadow`. It exposed quote-snapshot duplication and
missing derived temperature trends and is excluded from prospective evidence.

The cutoff-safe enrichment adapter writes:

- `outputs/aviation_weather_enrichment/latest.json`
- `outputs/aviation_weather_enrichment/journal.jsonl`

It combines the existing METAR/day-state observation with a batched
Open-Meteo current/hourly physics snapshot. Every row records METAR,
physics, and generation cutoffs. The fifth layer accepts an enriched row only
when its source cutoff is not later than the associated market-book capture.
Open-Meteo radiation and upper-air fields are model/current physics context,
not settlement truth or a claim of direct station observation.
