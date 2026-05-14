# YES LR Strategy

YES LR is the breakout ladder strategy for Polymeteo 2.0. Its job is to catch a cheap YES bucket when temperature, time, and momentum say the market has not repriced the next move yet.

This is not "buy every cheap YES". The strategy is split into four states:

- `YES_HOT`: touched/current breakout, cheap market price, positive edge, clean sources, no peak/stall risk. This is the only state that may become a $1-$2 micro-live candidate when live flags allow YES.
- `YES_NEXT`: next-bucket breakout shape exists, but it still needs closeout evidence. Collect and score it, do not live trade it yet.
- `YES_WATCH`: model value exists, but physical breakout is not confirmed. Observe only.
- `YES_BLOCKED`: source conflict, market/WU conflict, stale/historical date, mature price, or other hard blocker. Never trade; keep as training data.

## Gates

`YES_HOT` requires all of these:

- action is `YES_ladder_hot`;
- current market day;
- no major blockers and no caution flags;
- market price between `0.005` and `0.35`;
- edge at least `+12pp`;
- source quality is not `C`;
- day state is not `PEAK_LOCKED`, `STALLING`, or `PAST_PEAK`.

Stake guidance stays conservative:

- `$1` when the setup is clean but edge is below `+20pp`;
- `$2` when the setup is clean and edge is at least `+20pp`;
- `$0` for `YES_NEXT`, `YES_WATCH`, and `YES_BLOCKED`.

## Outputs

The all-city radar is written to:

- `reports/analysis/polymeteo_2_0_yes_lr_radar.json`
- `reports/analysis/polymeteo_2_0_yes_lr_radar.md`

For backward compatibility, the older YES ladder files are still written:

- `reports/analysis/polymeteo_2_0_yes_ladder_candidates.json`
- `reports/analysis/polymeteo_2_0_yes_ladder_candidates.md`

The daily shortlist can include `YES_HOT` as `YES LR HOT`. `YES_NEXT` appears as a wait/collection item so the system learns without forcing a trade.
