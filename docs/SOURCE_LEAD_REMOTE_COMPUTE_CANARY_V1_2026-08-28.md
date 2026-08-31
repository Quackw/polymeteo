# Source Lead Remote Compute Canary V1 — 2026-08-28

## Verdict

`PROVEN` for one immutable Server68 → Server174 → Server68 staging generation.

`PARTIAL` for production migration. No canonical Source Lead state, timer,
paper state, owner or PnL writer was switched. Server68 remains the sole
authority.

## Proof

- Boundary: `SOURCE_LEAD_REMOTE_STAGING_CANARY_V1_20260828`.
- Request id: `bd59590b7b84cc30864880c0c56f33b80475214f597d96a61f3f6dcc05f9d570`.
- Archive: `5,345,719 bytes`, SHA256
  `d6321657691c6cb952379bccc1f94d51722eeb5ca141ec5d74839dc705cdc376`.
- Server68 package: `1.46 s` wall, `1.17 s` CPU, `91,520 KB` peak RSS.
- Server174 compute: `3.16 s` wall, `2.67 s` CPU, `357,772 KB` peak RSS.
- Generation: `source-lead-bd59590b7b84cc30864880c0`.
- Five result files were verified on Server68 by exact size and SHA256.
- Verification receipt has `canonical_publish=false`.
- Result retains `12` station-days/signals, `pnl_double_counted=0` and
  `trading_mutations=0` semantics.

The first compute attempt failed closed because one transitive Python module
was absent from the request. The recursive closure was completed, tests were
added, a new immutable request id was generated, and only the new request was
accepted.

## Important limitation

All `12` lifecycle rows were `NEEDS_EVIDENCE`. Seven exact-token requests
returned honest Polymarket `404` for already closed tokens; the remaining rows
also did not create proven lifecycle output. This canary proves transport,
isolation and remote execution, but it does not yet prove a fresh active-token
cycle or semantic equality to a same-book local oracle.

Therefore production Source Lead timers remain on Server68. The next gate is
one active exact-token generation with independently captured inputs, then a
scheduled staging canary. Canonical publishing stays unavailable in the tool.

## Safety

- model / probability / Transition V2: unchanged;
- paper entries / owners / PnL: unchanged;
- live / orders / risk / Telegram: unchanged;
- shared writers: `0`;
- Server174 result is shadow staging only.
