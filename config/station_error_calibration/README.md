# Station error calibration artifacts

These CSV files are reviewed, read-only paper/shadow inputs for the existing
normal error calibration formula. They were generated from Open-Meteo
`previous_day1` forecast anchors and station-aligned historical daily maxima.

The runtime loader always excludes the target station-day and every later row,
so a replay cannot learn from its own result. The exact source path and SHA-256
are written into every atomic probability passport. The legacy generated
copies under `reports/analysis` remain a compatibility fallback only.

These artifacts do not authorize live trading, Telegram delivery, order
placement, or risk changes.

## Guangzhou / ZGGG

The ZGGG artifact covers 2026-05-01 through 2026-07-31. Its station-aligned
daily maxima come from ZGGG METAR observations in the IEM archive. A direct
Weather Underground check for 2026-07-07, 2026-07-27, 2026-07-30, and
2026-07-31 returned the same whole-C daily maxima (31, 32, 32, and 33 C) and
the observation name `Guangzhou/Baiyun`. This is source-alignment evidence,
not a claim that every historical row or future settlement is identical.
