# Late-day probability calibration shadow v1

This is an isolated paper/shadow candidate for the final-bucket probability
surface. It does not replace `atomic_probability_passport`, change its formula,
or feed any strategy, order, Telegram, sizing, risk, or live path.

The historical causal-like walk-forward found a time-local model error. At
16:00 station local time, a late-day mean/sigma adjustment improved the modal
bucket from 108/336 to 208/336, with improvement on 15 of 16 dates. The
candidate was still overconfident, and the 16:00 mean adjustment hit the frozen
-2 C search boundary on 15 dates. Therefore its probabilities are explicitly
`UNCALIBRATED` and have no monetary authority.

The frozen candidate observes only 14:00 and 16:00 local anchors, with a
20-minute evidence window. Morning rows and rows without a proven station
timezone, exact-run calibration compatibility, complete probability topology,
or unique YES market identity are retained as `NOT_APPLIED`.

The candidate preserves the existing observed-floor rule. It uses a stable
normal survival function for conditional tail probabilities because `1-CDF`
lost probability mass in an extreme historical replay. It never renormalizes
an invalid zero-mass result.

Run locally against an already saved atomic passport:

```bash
python3 work/build_late_day_probability_calibration_shadow_v1.py \
  --input /path/to/atomic_probability_passport.json \
  --output /tmp/late_day_probability_calibration_shadow_v1.json
```

There is deliberately no systemd unit, timer, service, deploy manifest, or
runtime consumer. Promotion requires a new prospective evidence set and a
separate decision. The current model and main repair remain unchanged.
