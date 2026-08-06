# Exact-degree and official closeout repair — 2026-08-06

## Scope

Paper/shadow only. Live trading, Telegram delivery, risk and orders are outside this repair.

## Confirmed defects

1. A station-day closeout could be accepted before the station crossed local midnight. A preliminary WU daily row could therefore become an apparent official result while the day was still open.
2. An already stored premature result was protected by the monotonic-final rule and could survive later rebuilds.
3. Station error memory built from `gfs_seamless` was applied to an exact-degree surface built from IFS, AIFS and Herbie. For RKSI this shifted the centre from about 34.48 C to about 38.67 C.
4. The 18-case readiness audit treated any non-empty calibration as proven and did not verify model identity.

## Repairs

- Every station-day closeout now requires station-specific local-day rollover before collection can become canonical.
- A premature stored result is retained as forensic evidence but is removed from decision influence until a post-rollover official final is proved.
- Atomic probability passports carry the forecast model identities and calibration provenance.
- Calibration is applied only when the calibration anchor model overlaps the current forecast model set. Incompatible memory remains visible as an observation and is not silently discarded.
- The airport transition money contract is versioned as v5. Old v4 positions are quarantined from current-version accounting rather than reinterpreted.
- The transition shadow requires proven calibration compatibility before a monetary action.
- The 18-case replay readiness audit reports model mismatch as `BROKEN`; it cannot call such a case money-ready.

## Acceptance evidence required

- Local targeted regression suite and full project suite pass.
- Two server 68 shadow generations show the new contract and separate preliminary/final weather fields.
- A current open station-day cannot produce a canonical official final.
- Incompatible GFS calibration does not move an IFS/AIFS/Herbie exact-degree surface.
- Master accounting state and ledger agree after the scheduled cycle.
- Server 174 remains compatible and unchanged.
- Dale Proof is performed after deployment. A historical replay without compatible causal calibration remains `NO_EVIDENCE`, not proof of profitability.

## Safety boundary

No new blocking scan filter is introduced. Source gaps and incompatible evidence are preserved with explicit status and reason. They can prevent an unsupported paper monetary action, but they do not suppress observations or signals.
