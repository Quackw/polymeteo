# New York / KLGA — 2026-08-03 late 84–85°F transition

## Status and evidence boundary

Paper/shadow only. The screenshots prove the final 84–85°F market winner and a
late decisive repricing. They do not prove exact executable depth or the
weather trigger without the station and book replay.

## Resolution contract to verify in replay

- Expected airport station: New York LaGuardia (`KLGA`).
- Preserve the exact Polymarket Fahrenheit interval rule.
- Join the official WU result and resolved token before grading PnL.

## Visible market pattern

- 84–85°F spent much of the chart around 20–35%, weakened into the late window,
  then moved rapidly through approximately 80% to 100%.
- 82–83°F rose into roughly the 60–70% area before collapsing to zero.
- The pair is a candidate adjacent-interval transition rather than proof of a
  generic weather reversal.

## Repair and replay requirements

1. Recover KLGA temperature, running maximum, dew point, wind, cloud and
   precipitation observations with local publication times.
2. Recover synchronous 82–83°F, 84–85°F, next interval and NO prior-interval
   books with depth and fees.
3. Check whether the transition was visible before the market move or only
   after the settlement source updated.
4. Preserve the Fahrenheit two-degree bucket semantics; do not convert it into
   a one-degree Celsius ladder.
5. Store `NO_EVIDENCE` instead of declaring a profitable entry until the
   executable ask and subsequent bid are joined.

## Classification pending replay

`late adjacent Fahrenheit interval transition -> 84–85°F winner; executable lead/lag remains NO_EVIDENCE`
