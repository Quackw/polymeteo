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
