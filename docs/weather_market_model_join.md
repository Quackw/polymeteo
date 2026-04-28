# Weather Market + Model Join

- Market dataset: `/Users/mac/Documents/Погода/data/weather_city_day_research.jsonl`
- Forecast history: `/Users/mac/Documents/Погода/forecast_history.json`
- Output joined dataset: `/Users/mac/Documents/Погода/data/weather_market_model_join.jsonl`
- Market rows considered: `2810`
- Joined rows: `40`
- Unmatched market rows: `2770`

## What This Means

- This is the first place where market history and our weather model history meet on the same city-day.
- Today overlap is limited because our local weather history is still short.
- But this schema is the one we need for true model-vs-market research.

## Joined Cities

- `Tokyo`: `8`
- `Istanbul`: `5`
- `Moscow`: `5`
- `Tel Aviv`: `5`
- `Ankara`: `4`
- `Helsinki`: `4`
- `Shanghai`: `3`
- `Munich`: `2`
- `Amsterdam`: `1`
- `Madrid`: `1`
- `Paris`: `1`
- `Warsaw`: `1`

## Winner Position In Joined Rows

- `inner`: `23`
- `edge`: `10`
- `near_edge`: `5`
- `center`: `2`

## Sample Joined Rows

- `Amsterdam` `2026-04-09`: winner `20°C or higher` (edge) | real `20.0` | predicted `20.3` | error `-0.3`
- `Ankara` `2026-04-11`: winner `8°C or higher` (edge) | real `7.0` | predicted `8.0` | error `-1.0`
- `Ankara` `2026-04-12`: winner `8°C` (inner) | real `9.0` | predicted `10.0` | error `-1.0`
- `Ankara` `2026-04-13`: winner `12°C` (inner) | real `8.0` | predicted `9.0` | error `-1.0`
- `Ankara` `2026-04-09`: winner `8°C` (inner) | real `10.0` | predicted `11.0` | error `-1.0`
- `Helsinki` `2026-04-11`: winner `11°C` (inner) | real `10.0` | predicted `10.5` | error `-0.5`
- `Helsinki` `2026-04-12`: winner `11°C` (inner) | real `-2.0` | predicted `-1.4` | error `-0.6`
- `Helsinki` `2026-04-13`: winner `12°C or higher` (edge) | real `11.0` | predicted `11.5` | error `-0.5`
- `Helsinki` `2026-04-09`: winner `8°C or higher` (edge) | real `8.0` | predicted `8.5` | error `-0.5`
- `Istanbul` `2026-04-11`: winner `12°C` (inner) | real `9.0` | predicted `9.8` | error `-0.8`
- `Istanbul` `2026-04-12`: winner `12°C` (inner) | real `12.0` | predicted `12.8` | error `-0.8`
- `Istanbul` `2026-04-13`: winner `12°C` (inner) | real `12.0` | predicted `12.8` | error `-0.8`
- `Istanbul` `2026-04-06`: winner `18°C` (inner) | real `22.1` | predicted `21.5` | error `0.6`
- `Istanbul` `2026-04-09`: winner `13°C` (inner) | real `16.0` | predicted `16.8` | error `-0.8`
- `Madrid` `2026-04-09`: winner `26°C` (near_edge) | real `17.0` | predicted `18.5` | error `-1.5`
- `Moscow` `2026-04-11`: winner `5°C` (inner) | real `4.0` | predicted `4.5` | error `-0.5`
- `Moscow` `2026-04-12`: winner `10°C` (inner) | real `5.0` | predicted `5.5` | error `-0.5`
- `Moscow` `2026-04-13`: winner `11°C or higher` (edge) | real `10.0` | predicted `10.5` | error `-0.5`
- `Moscow` `2026-04-06`: winner `7°C` (inner) | real `8.2` | predicted `7.8` | error `0.4`
- `Moscow` `2026-04-09`: winner `3°C` (center) | real `5.0` | predicted `5.5` | error `-0.5`

## Next Step

- As forecast_history and snapshot history grow, this join will become the backbone for real NO-strategy backtesting.
- Then we can test whether our model was good specifically at rejecting losing tail buckets, not just predicting raw max.
