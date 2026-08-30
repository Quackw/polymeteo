# Peak cache file identity repair V1 — 2026-08-30

## Scope

The preceding peak-index repair exposed a separate cache defect: a new code
release changed the spelling of paths to unchanged shared-state journals.
The cache compared release-path strings and needlessly reread 261 MB of
weather plus bounded market tails. The prior first post-release run took
101 seconds / 10.063 CPU-seconds and hit its unchanged 192 MiB memory cap,
without OOM; the later warm run took 26 seconds / 2.382 CPU-seconds.

This repair changes only `work/build_peak_timing_shadow.py`, its tests and
the two hash manifests. No model, Transition V2, weather-source, entry, TP,
sizing, owner, position, PnL, timer, resource limit or activation boundary is
changed. Server174 is unchanged. Live/orders/risk/Telegram remain untouched.

## Implementation and safety

- Existing paths must identify the same actual file (`samefile`), and the
  original inode and bounded-offset checks must still pass.
- Cache v2 paths are normalised to the physical shared-state path. The old
  release alias can then disappear without invalidating the cache.
- Missing paths, changed inode, truncation and conflicting alias cursors do
  not select an offset that could silently skip evidence: they fall back to
  the existing safe scan/bootstrap behaviour.
- No schema version, quote history, causal cutoff, signature-state format or
  journal deduplication logic changes. No second writer or persistent process
  is introduced. Existing caches are migrated by their normal sole writer.

## Proof

- Focused tests: **57 passed**. Full suite: **6551 passed, 29 skipped,
  182 subtests**.
- Four new regressions: legacy source alias migration; replacement/truncation;
  market alias migration; conflicting or unproven alias rejection.
- Isolated full-run canary used identical caches, a shared clock and frozen
  mutable inputs. Old/new paths differed, actual source files did not.
- Both produced **82 identical rows and 62 identical appended journal rows**.
  Both read only new market lines (**967**, 297 accepted quotes); weather
  reread **0 lines**, market bootstrap **0 files**.
- Appended-journal SHA256 in both runs:
  `d6014f2971170cd64e0cc035e55c0205b78e13ace41d5bbbdd6bb4ca1830c177`.
- The migration adds a one-time small cache rewrite, not a claimed additional
  steady-state 85% speedup. Its benefit is avoiding repeat cold scans on each
  code release.

## Deployment

- Active release:
  `/opt/weather-hunt/releases/20260830T1930Z_peak_cache_file_identity_v1`.
- Actual activation: **2026-08-30T19:24:58.443104Z**.
- Rollback: `/opt/weather-hunt/releases/20260830T1920Z_official_peak_index_v1`.
- Backup: `/opt/weather-hunt/backups/20260830T1930Z_peak_cache_file_identity_v1`.
- Staged runtime identity **518/518 PROVEN**, protected freeze **20/20**.
- Paper-state SHA immediately before/after switch identical:
  `8ac842cd834a62631e5959fd10ee777a4c882637a25dfdafeedc5b020179827c`.
- Paired proof: `/tmp/peak-cache-identity-20260830T1930Z/proof.json`.

## Natural canary and final checks

The unchanged timer started the new release at **19:25:11Z**, finishing at
**19:25:43Z**, success: **32 wall seconds / 3.119314 CPU seconds**, 82 rows.
Immediately after a real release change, weather was `incremental` with
**0 reread lines**, and markets were `incremental` with **0 bootstrap files**,
967 new lines and 297 accepted quotes. Cache path normalisation was performed
by the existing writer, with no signature/schema migration.

This eliminates the previously observed first-release cold scan. The earlier
101-second cold run and this 32-second run have different incoming market
data; exact output equivalence is established by the separate fixed-input
canary, not inferred from that timing comparison.

- Runtime identity **518/518 PROVEN**, topology **126/126 PROVEN**;
  canonical mismatch/shared writers **0**.
- Protected freeze **20/20 PROVEN**, activation boundary unchanged.
- **167/167 positions and owners**, no removals or changed existing records
  in the checked canary window.
- No failed units on either server. Server174 executor active, NRestarts=0.
- Delivery gaps **0**. Fleet remains **AMBER**, 102 sources/routes supported,
  12 unchanged missing model contexts; the last fleet report has 103 measured
  post-direct-intake cards with no 300-second breach.
- Server68 remains CPU-contended: final load **9.74/7.51/6.84**. This is not
  hidden by the local cache improvement and no global load reduction is claimed.

Durable proof receipts: `equivalence.json`, `natural.json`, `activation.json`
and `final_health.json` in the backup above. Repair verdict: **PROVEN** for
release-safe incremental cache reuse, not global architecture readiness.

## Limits

This is a bounded background-cache repair, not a resolution of all Server68
CPU contention. Fleet remains AMBER unless its independent evidence says
otherwise; the twelve incomplete model contexts are outside this repair.
No profit or critical-path latency improvement is inferred from cache speed.
