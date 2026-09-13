# Current observation and complete-day forecast delivery repair

User authorized repair of fresh observation delivery into the passport and hourly forecasts. Installed on server68 (68.183.9.4, /opt/weather-hunt/new-chat), 2026-09-09 13:34–13:41 UTC. No code was changed on server174. No live/risk/order/Telegram switches changed.

## Current observation: proven in production

Root cause: ladder weather_snapshot uses day_max_source_observation for current_temp_c and observation_utc. Once temperature drops, the maximum's old timestamp incorrectly determines current-weather freshness.

The market source contract now separates current AWC/NWS observation from retained high-water evidence. Exact station, local date/timezone, existing observation_ready, finite temperature and observation <= snapshot receipt <= capture are required. WU/HKO branches, maxima, source roles and aviation_context high-water IDs remain unchanged. The atomic passport propagates current_observation and high_water_observed_at_utc explicitly. OMO remains shadow.

Production passport 13:36:42 UTC and the actual city-scope copy both contained:

| Station | Current °C | Observation UTC | Age at weather capture, min | Source status |
|---|---:|---|---:|---|
| KATL | 24 | 13:15 | 20.967 | complete |
| KAUS | 27 | 13:15 | 20.967 | complete |
| KHOU | 28.3 | 13:26 | 9.967 | complete |
| KORD | 22 | 13:10 | 25.967 | complete |
| KSEA | 13 | 13:15 | 20.967 | complete |

These are observation ages, not polling intervals or guarantees of future latency. The repair removes artificial 6–9-hour staleness; it does not accelerate provider publication.

Installed hashes:
- core/weather_market_source_contract.py: fe983007f0b3c56bf293bbfe5eedf63da202a692deb6c11e3f465e8b17cfd995
- core/atomic_probability_passport.py: 300f09398881d5da6493ab4706f8d31cba7dc046cfae2f9c71a53ebc3a7af9f4

Backup: outputs/current_observation_repair_20260909/20260909T133446Z on server68. Exact local originals/candidates, replay tests and install script: outputs/current_observation_repair_20260909/.

## Hourly forecasts: partial repair, eight current city-days restored/available

The 06 UTC cycle cannot contain earlier hours of a local day. Whole-day validation correctly rejects it. Previous complete cycles existed in server174's direct/aligned history; they were not available to the model runner after latest.json advanced.

The runner now retains at most four whole verified pair envelopes in its own output/forecast_pairs directory. Only an event blocked by hourly_anchor_missing may fall back, newest cycle first. The existing pack/unpack byte hashes, same-cycle constraints, scope, full local-day coverage, snapshot freshness and <=24-hour pair age still apply. No hours/models from different cycles are spliced. Corrupt or stale pairs are rejected. Latest already available events are unchanged. Per-event forecast_cycle_utc, pair receipt and forecast_selection are persisted; selected raw envelopes are archived with evidence.

Bootstrap copies were packed from exact archived 2026-09-09 00 UTC and 2026-09-08 18 UTC direct/aligned bytes. The base SHA receipt matched. New cycles are retained by normal runner calls; no additional network fetcher/service was introduced.

Actual normal runs:
- weather-free-market-model-v2.service: 13:41:57–13:42:15 UTC, success, 4.51 CPU seconds.
- weather-paper-city-scope-inputs-v1.service: 13:42:15–13:42:31 UTC, success, 2.27 CPU seconds.
- Ten-city packet 13:42:18 UTC: 14 available market-days, 2 unavailable, 308 contracts; includes tomorrow markets. Today specifically: 8 of 10 cities available.
- EFHK/EHAM/LTFM today use 2026-09-08 18 UTC.
- KATL/KAUS/KHOU/KORD today use 2026-09-09 00 UTC.
- KSEA today uses latest 2026-09-09 06 UTC.
- HKO/WSSS today still hourly_anchor_missing. Both have tomorrow forecasts.

Important unresolved boundary: full local-day forecasts eventually exceed the 24-hour age gate. For HKO/WSSS today the required cycle is already outside that bound. Do NOT extend freshness or mark partial curves complete. A separately validated remaining-day forecast conditioned on reached maximum is needed to provide continuing late-day coverage. This repair alone does not finish the intraday model.

Changed runner: work/run_free_market_model_v2.py SHA f4cd51be060c36aa52b85fd5b553c52c53778cf2dbda3d14f2f556e87e190bf6.
Backup: outputs/hourly_cycle_repair_20260909/20260909T134100Z on server68.

New delivery policy uses a new evidence directory `evidence_complete_day_pair_v1` under each model output. The original evidence.sqlite is retained unchanged. Prior/new evidence epochs are not silently pooled; old cases are not included in the new epoch's scoreboard. Future code/policy changes still trigger identity rejection in this new directory. This matters when interpreting counts and scores.

## Verification and limits

86 repository tests passed (weather contract, atomic passport, free model and pair delivery), plus four candidate negative/identity tests. Added fallback test checks whole-pair restoration, actual-cycle persistence and bad-hash rejection. Saved production-snapshot replay preserves all already available events exactly.

At 13:43:24 UTC both runtime manifests had zero mismatches; stabilization freeze had zero mismatches across 23 protected artifacts. Main paper bridge's last completed run was successful at 13:39:38 UTC (before hourly repair verification; no claim of a subsequent entry from this change).

Server68 snapshot 13:43 UTC: 2719 MiB available RAM, 216 MiB allocated swap, load averages 5.42/4.91/4.55. This does not prove the historical load problem resolved or measure current swap I/O. No broad server-health claim.

Active paper city scope remains WSSS EFHK EHAM LTFM HKO KAUS KHOU KORD KSEA KATL. Existing positions and the separate five-city evaluation pilot were not expanded or reset. No profitability claim.
