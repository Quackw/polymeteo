# Weather Market Backtest Snapshot

- DB: `external/poly-market-backtesting/data/polymarket.sqlite` by default, or
  `POLYMARKET_BACKTEST_DB` / `--db` when the external backtest workspace is
  stored outside the live Polymeteo folder.
- City-day dataset: `/Users/mac/Documents/Погода/data/weather_city_days.jsonl`
- Weather markets found: `33164`
- Highest-temperature bucket markets: `25437`
- Distinct city-days in highest-temperature markets: `2810`
- Clean city-days with exactly 1 YES winner: `2692`
- City-days with malformed / incomplete resolution: `118`

## Resolution Mix

- YES: `3656`
- NO: `25004`
- Unknown/skipped: `4504`

## Market Types

- `highest_temp_bucket`: `25437`
- `rain`: `4068`
- `storm_hurricane`: `2768`
- `other_weather`: `455`
- `snow`: `337`
- `global_temp_bucket`: `99`

## Sources

- `wunderground`: `24360`
- `unknown`: `7831`
- `noaa`: `923`
- `nhc`: `50`

## Top Cities

- `London`: `3295`
- `New York City`: `2585`
- `Dallas`: `1099`
- `Seoul`: `1090`
- `Toronto`: `1090`
- `Atlanta`: `1086`
- `Seattle`: `1086`
- `Buenos Aires`: `1082`
- `Chicago`: `770`
- `Miami`: `767`
- `Wellington`: `758`
- `Ankara`: `751`
- `NYC`: `723`
- `Sao Paulo`: `587`
- `Paris`: `586`
- `Munich`: `422`
- `Lucknow`: `418`
- `Tokyo`: `381`
- `Tel Aviv`: `375`
- `Shanghai`: `354`

## Buckets Per City-Day

- `1` buckets: `5` city-days
- `2` buckets: `4` city-days
- `3` buckets: `5` city-days
- `4` buckets: `4` city-days
- `5` buckets: `2` city-days
- `6` buckets: `9` city-days
- `7` buckets: `1196` city-days
- `8` buckets: `8` city-days
- `9` buckets: `433` city-days
- `10` buckets: `3` city-days
- `11` buckets: `1059` city-days
- `12` buckets: `2` city-days
- `13` buckets: `2` city-days
- `14` buckets: `19` city-days
- `16` buckets: `30` city-days
- `17` buckets: `1` city-days
- `18` buckets: `28` city-days

## Sample City-Day Groups

- `Amsterdam` on `April 10`: `11` buckets | YES `1` | NO `10` | winner `14°C or below`
- `Amsterdam` on `April 11`: `11` buckets | YES `1` | NO `10` | winner `17°C`
- `Amsterdam` on `April 12`: `11` buckets | YES `1` | NO `10` | winner `15°C`
- `Amsterdam` on `April 13`: `11` buckets | YES `1` | NO `10` | winner `14°C`
- `Amsterdam` on `April 14`: `11` buckets | YES `1` | NO `10` | winner `15°C`
- `Amsterdam` on `April 3`: `11` buckets | YES `1` | NO `10` | winner `12°C`
- `Amsterdam` on `April 4`: `11` buckets | YES `1` | NO `10` | winner `15°C`
- `Amsterdam` on `April 5`: `11` buckets | YES `1` | NO `10` | winner `15°C`
- `Amsterdam` on `April 6`: `11` buckets | YES `1` | NO `10` | winner `13°C`
- `Amsterdam` on `April 7`: `11` buckets | YES `1` | NO `10` | winner `16°C`
- `Amsterdam` on `April 8`: `11` buckets | YES `1` | NO `10` | winner `15°C or higher`
- `Amsterdam` on `April 9`: `11` buckets | YES `1` | NO `10` | winner `20°C or higher`
- `Ankara` on `April 1`: `11` buckets | YES `1` | NO `10` | winner `17°C or higher`
- `Ankara` on `April 10`: `11` buckets | YES `1` | NO `10` | winner `7°C`
- `Ankara` on `April 11`: `11` buckets | YES `1` | NO `10` | winner `8°C or higher`
- `Ankara` on `April 12`: `11` buckets | YES `1` | NO `10` | winner `8°C`
- `Ankara` on `April 13`: `11` buckets | YES `1` | NO `10` | winner `12°C`
- `Ankara` on `April 14`: `10` buckets | YES `1` | NO `9` | winner `17°C`
- `Ankara` on `April 15`: `2` buckets | YES `0` | NO `2` | winner `unknown`
- `Ankara` on `April 2`: `11` buckets | YES `1` | NO `10` | winner `18°C`

## Why This Helps

- This is market history, not airport-weather history.
- It tells us how Polymarket structured and resolved weather markets in the past.
- We now also have a city-day dataset, which is the right level to later join with our airport-weather model.
- For NO-monetization, this is useful only after we join it with our own weather model and entry logic.
- Raw NO dominance in bucket markets is expected because each city-day usually has one winning bucket and many losing buckets.
