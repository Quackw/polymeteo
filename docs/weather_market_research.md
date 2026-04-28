# Weather Market Research Layer

- Input city-day dataset: `/Users/mac/Documents/Погода/data/weather_city_days.jsonl`
- Output research dataset: `/Users/mac/Documents/Погода/data/weather_city_day_research.jsonl`
- Total city-days: `2810`
- Edge winners: `512`
- Near-edge winners: `380`
- Center winners: `498`

## Why This Layer Matters

- This is the first dataset shaped for NO research, not just raw market history.
- It tells us whether the winning bucket tends to sit at the edge of the ladder or closer to the middle.
- For NO monetization, edge and near-edge winners are usually the most interesting because tail buckets are often where market overreaction lives.

## Winner Position

- `inner`: `1383`
- `edge`: `512`
- `center`: `498`
- `near_edge`: `380`
- `unknown`: `37`

## Buckets Per Day

- `1` buckets: `5`
- `2` buckets: `4`
- `3` buckets: `5`
- `4` buckets: `4`
- `5` buckets: `2`
- `6` buckets: `9`
- `7` buckets: `1196`
- `8` buckets: `8`
- `9` buckets: `433`
- `10` buckets: `3`
- `11` buckets: `1059`
- `12` buckets: `2`
- `13` buckets: `2`
- `14` buckets: `19`
- `16` buckets: `30`
- `17` buckets: `1`
- `18` buckets: `28`

## Sources

- `wunderground`: `2706`
- `noaa`: `69`
- `unknown`: `35`

## Top Cities

- `New York City`: `447`
- `London`: `365`
- `Dallas`: `132`
- `Seattle`: `131`
- `Atlanta`: `130`
- `Buenos Aires`: `130`
- `Seoul`: `130`
- `Toronto`: `130`
- `Chicago`: `85`
- `Miami`: `85`
- `Ankara`: `83`
- `Wellington`: `83`
- `Paris`: `59`
- `Sao Paulo`: `59`
- `Munich`: `41`
- `Lucknow`: `40`
- `Tel Aviv`: `36`
- `Tokyo`: `36`
- `Shanghai`: `33`
- `Singapore`: `33`

## Sample Edge / Near-Edge Days

- `Amsterdam` on `April 10`: winner `14°C or below` | position `edge` | tails `14°C or below` / `24°C or higher`
- `Amsterdam` on `April 8`: winner `15°C or higher` | position `edge` | tails `5°C or below` / `15°C or higher`
- `Amsterdam` on `April 9`: winner `20°C or higher` | position `edge` | tails `10°C or below` / `20°C or higher`
- `Ankara` on `April 1`: winner `17°C or higher` | position `edge` | tails `7°C or below` / `17°C or higher`
- `Ankara` on `April 11`: winner `8°C or higher` | position `edge` | tails `-2°C or below` / `8°C or higher`
- `Ankara` on `April 4`: winner `12°C or higher` | position `edge` | tails `2°C or below` / `12°C or higher`
- `Ankara` on `February 2`: winner `8°C or higher` | position `edge` | tails `2°C or below` / `8°C or higher`
- `Ankara` on `February 28`: winner `8°C or higher` | position `edge` | tails `0°C or below` / `8°C or higher`
- `Ankara` on `February 8`: winner `10°C or higher` | position `edge` | tails `4°C or below` / `10°C or higher`
- `Ankara` on `January 22`: winner `2°C or below` | position `edge` | tails `2°C or below` / `8°C or higher`
- `Ankara` on `April 5`: winner `16°C` | position `near_edge` | tails `7°C or below` / `17°C or higher`
- `Ankara` on `April 8`: winner `9°C` | position `near_edge` | tails `8°C or below` / `18°C or higher`
- `Ankara` on `February 10`: winner `6°C` | position `near_edge` | tails `1°C or below` / `7°C or higher`
- `Ankara` on `February 14`: winner `11°C` | position `near_edge` | tails `4°C or below` / `12°C or higher`
- `Ankara` on `February 3`: winner `6°C` | position `near_edge` | tails `1°C or below` / `7°C or higher`
- `Ankara` on `February 4`: winner `7°C` | position `near_edge` | tails `2°C or below` / `8°C or higher`
- `Ankara` on `February 5`: winner `8°C` | position `near_edge` | tails `7°C or below` / `13°C or higher`
- `Ankara` on `January 24`: winner `7°C` | position `near_edge` | tails `2°C or below` / `8°C or higher`
- `Ankara` on `January 30`: winner `11°C` | position `near_edge` | tails `6°C or below` / `12°C or higher`
- `Ankara` on `March 1`: winner `9°C` | position `near_edge` | tails `2°C or below` / `10°C or higher`

## What We Can Test Next

- Whether our weather model is especially good at rejecting losing tail buckets.
- Whether after-peak calm days push the winner toward the center or keep it away from upper tails.
- Whether NO on upper-tail buckets works better than NO on lower-tail buckets in specific cities.
