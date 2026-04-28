# Parallel Consensus Verification Summary

- Generated UTC: `2026-04-28T13:45:12+00:00`
- Status: `pending_30_day_window`
- Matched station-days: 0
- Primary MAE: None
- Consensus MAE: None
- Primary bias: None
- Consensus bias: None
- Consensus win rate: None

## Station Split

| Station | N | Primary MAE | Consensus MAE | Consensus win rate |
|---|---:|---:|---:|---:|

## Regime Split

| Regime | N | Primary MAE | Consensus MAE | Consensus win rate |
|---|---:|---:|---:|---:|

## Decision Rule After 30 Days

- Promote only if consensus MAE is at least 0.2C better overall and does not degrade any core trading city by more than 0.2C.
- Keep as backup if overall MAE is similar but it catches high-spread or regime-specific failures.
- Reject or iterate if consensus MAE is worse by 0.2C or more, or if reason-code coverage is too sparse.
