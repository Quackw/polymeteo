# WEATHERBUCK_DEEP_DIVE_V1 handoff

## Scope and safety

This was a read-only forensic continuation of `WEATHERBUCK_PORTFOLIO_AUDIT_V1`.
No runtime state, position, TP, sizing, probability model, Transition V2, live,
orders, risk or Telegram surface was changed. WeatherBuck remains
`CLOSEOUT_ONLY_MARGINAL_VALUE_UNPROVEN`.

## Fresh Server68 proof

At `2026-08-26T12:48:52Z`, read-only SSH established:

- ExecStart is `/usr/bin/python3 /opt/weather-hunt/new-chat/work/run_weatherbuck_early_paper.py --closeout-only`;
- runner SHA256 `09bbb67fc537bf1c166597b4b3d7855af7b3078c97094c8fc80daa5d477b3157`;
- unit SHA256 `830499f55fa83d943b51db0904b2f6761169f3216c248532c58733a4c37bf945`;
- last natural cycle `2026-08-26T12:42:09+00:00`, result `success`;
- `1146` rows: `884 open / 237 closed_replaced / 25 closed_official`;
- last journal receipt: `entry_mutations=0`, `new_entry_evaluations=0`,
  `live_order_mutations=0`;
- timer active and enabled; failed units `0`.

The natural cycle changed only the state/journal generation timestamp. Position
counts and statuses stayed unchanged.

## Inputs

- V1 immutable state snapshot SHA256:
  `d266aed4216eb58f7399db4860a3f3038a4387c8457b2719cb36c05c81fedc08`;
- immutable journal SHA256:
  `0891ace14c249aae9f22cf230a2d2768dd669439539fb24d9532e9a7da006e28`;
- `WEATHERBUCK_EARLY_VALUE.json` SHA256:
  `8a84e0c34a79b797bb76286c3170eb0da0ecee8b63df1e09ebd950f11fd6e284`;
- exact-token pair settlement cache SHA256:
  `c154ab84823a38f47f99277c4c68693c368231a05182233031a9d6b5d2aa7717`;
- 2026-08-17 closeout-only archive state SHA256:
  `5ac8624c614a7bbc13e5f089494b83fed3201af585320c1518fb2b0722c0d38e`.

## Main result

- `1146` records -> `996` IDs -> `916` identity-safe positions;
- exact-token official outcome recovered for `897/916`; conflicts `0`;
- `55` journal entries occurred after official market close and are excluded;
- common economic cohort: `842` positions / `$884.10` capital;
- HOLD: `75 wins / 767 losses`, `-$394.4038`, ROI `-44.61%`;
- Quick portfolio: `-$348.8544`, ROI `-39.46%`, uplift vs HOLD `+$45.5493`;
- TP25 portfolio: `-$346.1655`, ROI `-39.15%`, uplift vs HOLD `+$48.2383`;
- TP75 portfolio: `-$338.0222`, ROI `-38.23%`, uplift vs HOLD `+$56.3816`.

The positive legacy lane sums are conditional on reaching TP. Once non-hits
receive their official settlement outcome on the same cohort, every lane is
negative. Historical portfolio profitability is contradicted. A repeatable
forward early-resale edge remains unproven.

## Evidence limits

- all `916/916` identity-safe entries have a missing or >300-second book age
  against the journal entry receipt; the 300-second limit is an audit
  sensitivity threshold, not a legacy gate;
- strict causal hits under that threshold: `0 / 0 / 0`;
- only `13` retained quote sequences have gaps <=600 seconds, and none proves
  complete exchange-continuous coverage through settlement;
- recorded TP is first observed, not necessarily first market touch;
- Quick/TP25/TP75 non-hits right-censored by replacement: `48 / 54 / 57`;
- visible depth arithmetic passed for recorded hits, but no real fill receipt
  exists;
- actual venue fees are unknown; calculations preserve legacy fixed 5% paper
  fees on entry and exit/settlement.

## Artifacts

- report: `docs/WEATHERBUCK_DEEP_DIVE_V1_2026-08-26.md`;
- all 916 timelines: `docs/WEATHERBUCK_DEEP_DIVE_V1_TIMELINES_2026-08-26.csv`;
- auditor: `work/audit_weatherbuck_deep_dive_v1.py`;
- focused tests: `tests/test_weatherbuck_deep_dive_v1.py`.

## Recommendation

If one forward-only lane is authorized later, freeze TP25. It is the best
information compromise: more observations than TP75, more price cushion than
Quick/TP0, and shorter median time than TP75. This is an experiment choice,
not a profitability claim. Do not implement it from this handoff.

## Verification

- focused auditor test: `4 passed in 0.10s`;
- full suite: `6243 passed, 29 skipped, 10 warnings, 180 subtests passed in 41.13s`.

The warnings are pre-existing `datetime.utcnow()` deprecations outside the new
auditor. No test failed.
