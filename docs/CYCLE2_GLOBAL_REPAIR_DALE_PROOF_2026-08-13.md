# Cycle-2 global repair — Dale Proof capsule — 2026-08-13

## Scope and verdict

Overall technical verdict: **PROVEN with two explicit observation windows**.
The bounded laboratory, official cycle accounting, PSF source architecture,
runtime identity and storage recovery are directly proven.  Profitability is
**NOT PROVEN**.  Thirty-six cycle-2 entries still lack official token
settlement, and the old laboratory OOM remains visible in the topology until
the mandatory 24-hour clean window elapses.

## Atomic claims

| Claim | Verdict | Fresh primary signal |
|---|---|---|
| Laboratory no longer retains an unbounded hot JSON state | PROVEN | Hot state about 25 MB, durable SQLite archive about 51 MB, 13,886 archived evaluations, 355 hot pending evaluations |
| The repaired laboratory runs without a new OOM | PROVEN for the post-deploy window | Natural and manual canaries returned success, `NRestarts=0`, and kernel OOM count after 06:30 UTC was zero |
| Cycle 2 is officially and honestly re-counted | PARTIAL | 288 HOLD entries; 252 official closes; 15W/237L; -14.09930193 USD; 36 pending |
| A single winner no longer hides the cohort | PROVEN | Largest positive case +92.28387333 USD; official PnL without it -106.38317526 USD |
| Screenshot learning is separated from trading authority | PROVEN | 45/45 registry cases valid; PSF observer has `decision_influence=false`, no orders, live, risk or Telegram changes |
| The new PSF architecture can produce forward candidates | PROVEN | Natural generations produced five, then three current `PROVEN` non-monetary observations; withdrawn rows disappeared when proof changed |
| The PSF architecture is profitable | UNPROVEN | No independent official closeout cohort yet |
| Installed server68 code matches the frozen repair package | PROVEN | Runtime identity 163/163 entries matched |
| Active runtime ownership is explicit | PARTIAL | 84/85 active units `PROVEN`; only the repaired lab remains `NO_EVIDENCE` because its historical OOM is still inside 24 hours |
| Server storage has a safe near-term margin | PROVEN | Actual disk 77.159%; projected midnight 87.85%, below 88% warning; dead-man recovered after two clean cycles |
| Off-host evidence is recoverable | PROVEN | Cold archives and legacy backups exist on server174 with exact source SHA-256 and restore manifest; server174 is active, has 61% disk use and zero OOM in 24 hours |

## Reproducible checks

- focused closure suite: **180 passed**;
- screenshot registry: **45 cases, valid, zero errors**;
- Python compilation and `git diff --check`: pass;
- server68 runtime identity: **PROVEN, 163/163**;
- server68 final topology: **84 PROVEN / 1 NO_EVIDENCE / 0 BROKEN**;
- server68 dead-man: **PROVEN**, no active incident after recovery;
- server174 executor: active/running, `NRestarts=0`, no failed units and no
  kernel OOM in the last 24 hours.

## Safety boundary

All repairs remain paper/shadow.  Live trading, real orders, risk settings and
Telegram trading actions were not enabled.  The next valid model decision is
not to loosen filters: wait for the 36 settlements, official-close the forward
PSF observations, and quarantine weak lines only at the next declared cohort
boundary using predeclared evidence.
