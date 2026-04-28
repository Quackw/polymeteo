"""Trading-adjacent shadow modules.

This package is intentionally separated from live execution. Modules here may
prepare decision state for future trading-bot rollout, but they must not place
orders or override primary forecast routing by default.
"""
