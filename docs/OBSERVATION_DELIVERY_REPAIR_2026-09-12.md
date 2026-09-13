# Current METAR delivery repair — 2026-09-12

Owner: server68 weather_hunt_runtime. Installation evidence and narrow rollback:
`outputs/observation_delivery_repair_20260912/`.

## Behavior

The source contract compares eligible operational observation candidates by the
actual observation clock. The local AviationWeather record is admitted only with
matching station, local date, raw METAR temperature and causal receipt. It carries
a stable raw-report ID. US T-group precision is bound to the original report,
preventing a false conflict between 23°C and 22.8°C from the same METAR.

Temperature in heating inputs follows that bound current record; other weather
variables retain their own clocks. HKO retains its separate official source.
Operational current temperature never acquires daily settlement-max authority.
Existing correct nocturnal maxima, finalized maxima and market rule units remain
separate from this update.

## Prompt diagnostic calculation

The existing US-official collector already batches AWC observations for the active
airports. Its new ExecStartPost invokes the bounded hourly diagnostic consumer.
No new timer, external request, CLOB capture or order is introduced.

The original passport hook 95 invokes the same release and uses the same writer
lock. Identical passport, forecast pair, code and bound observation IDs skip
calculation. Receipt-only polls cannot create a second forecast run. The report
explicitly stores DIAGNOSTIC_OBSERVATION_JOIN, the referenced passport generation,
source snapshot hash, selected raw evidence and separate calculation identity.
The canonical passport and historical market decisions are not overwritten by
this faster diagnostic join. The canonical ladder remains on its existing
five-minute schedule.

Scorer hook 96 is unchanged. It imports the new calculation identity separately;
no probability, calibration validation, strategy gate or risk setting is changed.
API publication latency and the 1800-second observation freshness limit remain.

## Deployments

Initial installation 13:23:41 UTC. Precision follow-up 13:32:00 UTC.
Current diagnostic release:
`/opt/weather-hunt/state/server68/observation-delivery-v1/releases/20260912T134120Z`.
Canonical changed files: core/current_airport_observation_v1.py,
core/weather_market_source_contract.py, core/heating_weather_inputs_v1.py.
Changes are backed up with SHA fences. Restore precision_installation first,
then installation to fully roll back; preserve all evidence databases and positions.

## Verification

93 focused tests passed (including all active airport identities and HKO exclusion,
raw/clock mismatch, local midnight, precise METAR and immutable maxima).
The follow-up server canary had 20 AVAILABLE_RESEARCH outputs for ten cities,
GFS and ICON. Ordinary-cycle evidence is recorded separately in acceptance_samples.
Availability is not accuracy, calibration or a profitability claim.

Final cache-version repair installed 13:41:23 UTC. Working trend cache is versioned in state_version; immutable runs are retained. Final ordinary diagnostic run 13:42:01: 20/20 available. Scorer imported latest row explicitly, no backlog. See final REPORT.md and ACCEPTANCE.json.
