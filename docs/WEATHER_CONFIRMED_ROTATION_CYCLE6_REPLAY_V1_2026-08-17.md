# Weather-confirmed rotation Cycle 6: causal development replay

## Verdict

`PARTIAL` for the rotation signal as causal market information.

`CONTRADICTED` for promotion as a profitable basket selector in its current
form.  The replay is historical development evidence, not forward validation.
It did not change the frozen Cycle 6 cohort or any live/orders/risk/Telegram
setting.

## Evidence envelope

- Runtime/PnL source identity: `PROVEN`, server68, role
  `weather_hunt_runtime`, authority `paper_strategy_state`, root
  `/opt/weather-hunt/new-chat`.
- Source dates: 2026-08-12 through 2026-08-16.
- Architecture journal rows streamed: 450,322.
- Exact clean heating/continuation gate rows retained: 713.
- Aligned atomic generations replayed: 1,224 of 3,853 archived files; 2,629
  were skipped by the generation filename index without decompression.
- Server execution: transient paper-only unit, capped CPU/RAM, no failed units
  at completion.
- Local focused verification: 21 passed.

## Economic result (alternative lines kept separate)

### Market taker, official HOLD

- Four independent station/date opportunities, four full $10 VWAP entries.
- Capital: $41.70723934.
- Official result: +$10.69276066.
- Wins/losses: 1/3.
- Largest winner: +$41.99541985, KLGA 2026-08-15.
- PnL without the largest winner: -$31.30265919.

Therefore the positive headline is entirely winner-concentrated and is not
profit proof.

### Limit entry

- Zero fills.
- Three expired unfilled; one was not placed because the computed limit was
  outside the frozen band.
- Limit PnL remains `NO_EVIDENCE`.

### TP and split accounting

- Realized paper TP25/50/90: $0; no TP lane closed.
- Official residual of the alternative split line: +$2.67319017.
- Open mark: zero at report time.
- The official residual is not added to full-position HOLD PnL.

## Correct calendar split

Development dates 2026-08-12 through 2026-08-14:

- two opportunities;
- capital $20.86280956;
- official HOLD -$20.86280956.

Internal late holdout dates 2026-08-15 and 2026-08-16:

- two opportunities, both on 2026-08-15;
- capital $20.84442978;
- official HOLD +$31.55557022;
- without the largest winner: -$10.43984962.

The late split is still development evidence because the hypothesis was formed
with knowledge of this historical period.

## Case findings

1. KLGA 2026-08-12 selected +2 (88F) at 18.70 cents average: official loss
   -$10.40649606; no positive causal reprice.
2. ZSPD 2026-08-13 selected +2 (30C) at 8.74 cents average: official loss
   -$10.45631350; no positive causal reprice.
3. LTFM 2026-08-15 selected +2 (25C) at 12.03 cents average: the target was
   reached and later invalidated by a higher authorized maximum; official loss
   -$10.43984962.
4. KLGA 2026-08-15 selected +2 (84F) at 19.08 cents average: official winner
   +$41.99541985.  A later full-depth bid supported an executable +83.34%
   return, so this is the only `PROVEN` pre-reprice window.  The target-reached
   authority gate did not activate, so the frozen TP lanes did not close.

## What this proves about the basket problem

All four monetary opportunities selected offset +2.  The rotation condition
did add causal market information in one case, but the downstream probability
ranking still pushed the system into the upper-tail basket.  Three of four +2
baskets lost officially.  Rotation alone therefore does not repair basket
selection.

The next model experiment, if authorized, should be a new isolated frozen
paper line that keeps the same causal rotation proof but permits only the exact
next listed basket (+1).  It must not replace or rewrite the current Cycle 6
cohort.  The existing replay period may be used to develop the contract, while
profit claims require new forward station/date closures.

## Artifact

Ignored runtime result:
`outputs/research/weather_confirmed_rotation_cycle6_replay_v1_20260816.json`.
