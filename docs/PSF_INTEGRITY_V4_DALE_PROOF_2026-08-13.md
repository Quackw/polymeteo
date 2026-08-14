# PSF integrity v4 — Dale Proof capsule — 2026-08-13

## Scope and verdict

Technical verdict: **PROVEN** for the prospective paper/shadow repair and the
observed server68 canary window. Profitability remains **UNPROVEN** and is not
inferred from screenshots or from the absence of new entries.

The repair closes four bounded gaps: universal source authority for direct
paper-entry writers, a visible but non-monetary reached-bucket diagnostic,
exact-generation receipt synchronization, and one coherent exposure per
physical station/date/bucket after the new boundary.

## Atomic claims

| Claim | Verdict | Fresh primary signal |
|---|---|---|
| Every direct `OPEN_PAPER` writer has an explicit authority contract | PROVEN | AST closure test finds only the reprice laboratory and station-jump lifecycle; both declare and validate their permitted authority path |
| A fast reached bucket is visible without becoming settlement authority | PROVEN | Two natural v4 generations emitted 80 `OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC` rows each; every row had `monetary_permission=false` and `decision_influence=false` |
| Atomic data, source receipt and consumers remain generation-coherent | PROVEN | Natural generation `3c769319-...` matched across atomic, authority, architecture and lab; the independent next generation `0852534f-...` also matched across all four |
| A stale authority receipt cannot authorize a newer atomic generation | PROVEN | Direct adversarial test rejects cross-generation and stale authority; runtime held downstream until the matching authority artifact appeared |
| Contradictory same-bucket exposure is prevented prospectively | PROVEN | YES/NO and cross-family adversarial tests are rejected by the physical bucket key; zero new conflicting groups appeared after the activation boundary |
| Historical laboratory evidence was preserved | PROVEN | Migration retained 957 active and 1,986 closed paper positions; no historical row was rewritten to satisfy the new rule |
| The new code is the code running on server68 | PROVEN | Final runtime identity status `PROVEN`, 164/164 frozen entries, manifest `server68-cycle2-source-authority-coherent-exposure-v4-20260813` |
| The canary changed trading authority | PROVEN false | Both natural generations reported `orders_sent=false`, `live_changed=false`, `risk_changed=false`, `telegram_sent=false`; no new monetary action was opened |
| The repair is profitable | UNPROVEN | Two natural generations prove operation and safety only; independent official closeouts are still required |

## Reproducible checks

- focused implementation and closure suite: **206 passed**;
- broader combined repair suite before deployment: **249 passed**;
- PSF registry replay: **50 cases, valid, zero schema/identity errors**;
- direct adversarial capsule: **8/8 passed**;
- Python compilation and `git diff --check`: passed;
- server68 final runtime identity: **PROVEN, 164/164**;
- two independent natural post-boundary generations reached the reprice lab
  with exact matching authority receipts;
- reprice lab peak memory in the canary window: about **159 MB**, swap peak
  **0 B**, `NRestarts=0`, `Result=success`;
- architecture and authority services: `NRestarts=0`, `Result=success`.

## Server boundary

At the final canary snapshot server68 had about 14.1 GB available, 83% disk
use, and about 3.14 GB available memory. No new kernel OOM appeared during the
repair window. The only failed unit was the independent dead-man, whose current
reason was `disk_capacity_projected_warning`; this is a real capacity warning,
not a PSF or model failure, and remains visible for the separate archive/storage
workflow.

## Safety boundary

The deployment is paper/shadow only. Live trading, real orders, risk settings
and Telegram trading actions were not enabled. Existing historical overlaps
remain visible for honest cycle accounting; the coherent-exposure rule starts
only at the declared `source_authority_and_coherent_exposure_v1` boundary.
