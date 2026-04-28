# DWD ICON Stats - 2026-04-28

| City | Status | Verdict | Mean 5d | Spread 5d | Tail range | Primary mean | Primary spread | Delta | Recommendation |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| EGLC | `OK` | `NEUTRAL` | 19.84 | n/a | n/a | 18.97 | 1.36 | 0.87 | Keep as optional cross-check; no production integration yet. |
| LFPB | `OK` | `NEUTRAL` | 23.80 | n/a | n/a | 24.08 | 1.23 | -0.28 | Keep as optional cross-check; no production integration yet. |
| EHAM | `OK` | `USEFUL` | 20.64 | n/a | n/a | 17.83 | 1.11 | 2.81 | Add `DWD ICON-EU` as shadow evidence first; do not wire into truth. |

## Notes

- `EGLC`: Open-Meteo DWD ICON-EU endpoint; deterministic only, no ensemble spread. Useful signal: Confirms primary stack; no standalone edge in this run.
- `LFPB`: Open-Meteo DWD ICON-EU endpoint; deterministic only, no ensemble spread. Useful signal: Confirms primary stack; no standalone edge in this run.
- `EHAM`: Open-Meteo DWD ICON-EU endpoint; deterministic only, no ensemble spread. Useful signal: Mean diverges from primary by +2.81C.
