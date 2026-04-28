# Trading Bot Readiness

## Current Status

The system is now ready for a safe trading-bot preparation phase, not for full autonomous execution.

Ready:

- primary forecast remains the live route
- consensus forecast runs in shadow mode
- alignment metrics are computed
- decision state is normalized
- JSONL evidence logs are available
- dashboard JSON is generated
- candidate state can be measured without affecting orders

Not ready:

- no automatic consensus override
- no production order placement
- no position sizing automation tied to consensus
- no 30-day statistical promotion decision yet

## Recommended Trading Bot Path

1. Paper trading with primary and consensus logged side by side.
2. Manual approval mode with explicit human confirmation.
3. Limited pilot on cities with settlement gates and evidence.
4. Optional consensus influence only after rollout gates pass.

## Operator Summary

The bot can now observe whether consensus would have changed a trade. It cannot execute that change. That is exactly the desired state for a safe trading-bot chassis.
