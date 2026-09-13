# Ten-city YES/NO admission and isolated wallet

Implemented locally, NOT installed as a production executor.

- Admission checks active station/current local date, exact settlement identity and unit,
  observation/book freshness, final probabilities, separately released calibration,
  timing conditioning, full entry/exit depth, minimum size and scenario net edge.
- Current-bucket NO forbidden. Upper NO requires authorized unreached maximum and post-peak confirmation.
- Wallet has separate YES/NO balances, one lifetime position per event, no legacy imports,
  full-depth marks with stale marks invalidated, exact-token settlement and duplicate protection.
- Fees remain a scenario. Neither fee accuracy nor profit is proven.
- Runner currently evaluates admission only; it deliberately provides no calibration release.
  Wallet execution and verified settlement ingestion are NOT connected.

Validation: 12 tests passed covering admission blocking, isolation, idempotence,
settlement token identity and stale marks (including existing trace tests).
Production server identity verified read-only at 2026-09-11T05:05:55Z.
Freshly downloaded inputs evaluated locally at 05:06:24Z: 45 lane checks,
0 admitted, all 45 event/book timestamps stale and all 45 uncalibrated.
These include 24 checks for non-current local days; counts are not unique trades.
Report: outputs/ten_city_admission_review_20260911/latest.json.

Outstanding: investigate passport lag; validate positive admission and release artifact
against a real calibration workflow; connect transactional wallet/settlement runner;
then bounded server canary before any recurring execution. Production unchanged.

## Runtime continuation 2026-09-11

Root cause of previous stale sample: five-minute ladder cadence versus 180-second
entry freshness limit. Passport finishes 15–19 seconds after ladder completion;
logs do not establish a stuck passport. Do not increase the freshness limit.

Added transactional executor `work/run_ten_city_paper_executor_v1.py` with isolated
SQLite wallet and compressed immutable generation inputs, unique generation IDs,
separate YES/NO balances, and mark invalidation on missing/stale exit books.
Calibration release ingestion remains disconnected and therefore entries fail closed.
Settlement consumer remains disconnected: do not promote this executor to admission
until both calibration and verified closeout ingestion are implemented and tested.

Installed isolated release on server68:
`/opt/weather-hunt/state/server68/ten-city-paper-executor-v1/releases/20260911T0610`.
State: `/opt/weather-hunt/state/server68/outputs/ten_city_paper_executor_v1`.
Unit: `weather-ten-city-paper-executor-v1.service`, CPU 5%, memory 128M, no network.
Passport OnSuccess adds this unit; no extra collector polling timer.
Preinstall passport configuration saved in `ten-city-paper-executor-v1/preinstall`.
Rollback: remove only the new 85-ten-city-paper-executor-v1.conf drop-in and reload
systemd; preserve all paper.sqlite receipts. No old portfolio state was imported.

Nine targeted admission/wallet/transaction tests pass. Manual first canary returned
PAPER_CALIBRATION_BLOCKED with zero admissions and positions.

Systemd canary succeeded 06:07:37 UTC, 1.135 CPU seconds (26 wall seconds under
5% quota). Exact upper NO is selected from market_ladder by condition, interval,
event and generation, never by temperature label alone. All six code dependencies
are included in receipt identity. 16 tests pass, including positive synthetic YES,
unit mismatch, partial exit depth and exact NO selection. Synthetic admission is
not proof of calibrated real-world probability.

Natural OnSuccess cycle verified: passport captured 06:11:44, generated 06:12:06,
new executor evaluated 06:12:17.401 UTC and finished successfully 06:12:37,
1.148 CPU seconds. Thus evaluation was 11.4 seconds after publication and 33.4
seconds after capture. No STALE_EVENT gates; missing book gates remain distinct.
Zero admitted/created positions, calibration and heating conditioning remain blocked.
Runtime code SHA eaa78b9143f0e133532b9cd936a750e2c776c3799fcbc600e779ed6f62445e67.
Upstream cycle additionally waited on WU collector: it was stopped by TERM and
restarted 06:10:47. Cause not established; no WU changes made in this work.

## Exact settlement connected

Release 20260911T0618 installed on server68. Public Gamma GET only, at most one
ended-day open event per run, 30-minute per-event retry backoff, 5-second socket
timeout and 2MB response cap. No API credentials. Validates unique event/condition,
unique binary tokens, token-to-YES/NO mapping, closed + UMA resolved status,
non-future close time and exact 0/1 payouts. Raw response archived compressed in
settlement_evidence; wallet close and evidence commit together, including repeated
passport generations. No positions means no automatic API calls. Calibration stays
blocked. Unit allows internet address families for this public GET; timeout45s,
CPU5% and memory128M unchanged. Prior service backup retained.

15 targeted paper tests passed (19 including the four existing trace tests).
Systemd canary: success exit0, 1.185 CPU seconds. Read-only real Gamma validation
for highest-temperature-in-singapore-on-september-9-2026 returned VERIFIED_FINAL;
response SHA 0404f711b42302d140c0450e73b377baedc593e553cea639b446f05246a0be16.
Test only validated a returned token and did not create or close wallet positions.

WU restart root cause PROVEN: /var/log/apt/history.log records unattended Python
upgrade 06:10:23–06:10:39 UTC. /var/log/unattended-upgrades/unattended-upgrades-dpkg.log
explicitly lists `systemctl restart ... weather-wu-intraday-station-observations.service`
alongside dashboard/weather-hunt/other units. Systemd records TERM 06:10:46,
restart06:10:47, successful completion06:11:35. This was maintenance-triggered,
not an API timeout or unexplained self-crash. WU and update policies unchanged.

Final version-specific canary: evaluated06:18:32.703 UTC, success exit0,
CPU1.189536s, settlement_consumer_connected=true, admitted0, created0,
code SHA2b722f14941d5f1f46207d3dfd87430938b43d807e353a199973d898a9bd1b7e.
Earlier1.185s completion was an already-running previous-version cycle;
the version-specific receipt above supersedes that installation claim.
