# Shenzhen / ZGSZ — 2026-08-04 31°C winner and 32°C collapse

## Status and evidence boundary

Paper/shadow only. The screenshot proves that 31°C finished near 100% and that
32°C traded materially higher before collapsing. It does not by itself prove
the exact weather sequence, entry ask, exit bid, depth, fees, or publication
time of the settlement source.

## Resolution contract

- Market and settlement station: Shenzhen Bao'an (`ZGSZ`).
- Settlement source: Weather Underground daily history for `ZGSZ`.
- Market unit: whole degrees Celsius.

## Visible market pattern

- 31°C spent much of the displayed history around the 20–35% area and then
  repriced rapidly to the winning level.
- 32°C rose into roughly the 45–50% area before collapsing toward zero.
- This can represent a normal adjacent-degree transition, a late source
  publication, or temporary overpricing of the upper bucket. The screenshot
  alone cannot distinguish those explanations.

## Repair and replay requirements

1. Recover source receipt times and same-generation books for 30°C, 31°C,
   32°C and NO 31°C.
2. Preserve current, running maximum and official final separately.
3. Test whether 31°C was physically printed before its market repricing.
4. Test whether 32°C ever had causal weather support or was only a market
   overshoot.
5. Record missing source evidence as `NO_EVIDENCE` while retaining every
   quote and alternative bucket.
6. Grade forecast entry, confirmed-fact lag and upper-bucket fade separately.

## Classification pending replay

`adjacent-degree transition -> possible upper-bucket overshoot -> 31°C winner; exact causal entry remains NO_EVIDENCE`
