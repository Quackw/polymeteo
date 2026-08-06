# Station model calibration v2 repair — 2026-08-06

## Outcome

The exact-degree paper/shadow layer now has a separate causal forecast-error
memory built from the same IFS/AIFS family that supplies its forecast surface.
The legacy GFS/Open-Meteo memory is retained for history and fallback evidence;
it is not overwritten.

## Causal contract

For every station/local-date the builder:

1. selects each model's latest complete forecast that was available strictly
   before station-local midnight;
2. requires both IFS and AIFS;
3. averages them into one correlated-model ensemble anchor per station-day;
4. joins only the official maximum for the same settlement station and date;
5. admits that official result only after its recorded availability time;
6. writes one error row per station-day atomically;
7. records missing/conflicted sources as `NO_EVIDENCE` instead of training on
   a proxy.

Ordinary airports use the WU airport-history surface declared by the market.
Hong Kong uses only HKO Daily Extract `Absolute Daily Max`. VHHH is not used as
HKO truth. Istanbul/LTFM, Moscow/UUWW and Shenzhen/ZGSZ use exact, already-paid
Polymarket outcomes for historical calibration because the named NOAA surface
is not reproducible with the available public client and ZGSZ's declared WU
page resolves to Lau Fau Shan. These outcomes are never used as intraday
weather or to finalize an open event. Tail outcomes are excluded because they
do not prove one exact degree.

Polymarket rows use the winning market's recorded close time. WU and HKO pages
do not expose a reliable publication timestamp, so their availability is
conservatively set to noon on the following station-local day. The basis is
stored explicitly and is not represented as a measured publication time. This
prevents a previous-day result published after local midnight from leaking into
the new target day's decision boundary.

The ZGSZ/Lau Fau Shan settlement-source identity conflict remains `BROKEN` in
source health. A paid historical market result supplies calibration truth only;
it does not repair or hide the open-event source conflict.

## Verified local artifact

- 48 station files;
- 1,186 unique station-day rows;
- zero duplicate keys;
- zero forecast-availability violations against station-local midnight;
- zero rows without an official-result availability timestamp;
- zero official results treated as available before their station day ended;
- zero arithmetic inconsistencies;
- all rows identify `aifs|ifs` and preserve source hashes;
- all 48 model-history stations have source-aligned calibration rows;
- LTFM: 24 joined causal rows;
- UUWW: 24 joined causal rows;
- ZGSZ: 25 joined causal rows, while the independent settlement-source conflict
  remains visible.

For the 18 screenshot control cases, compatible causal calibration is now
available for 18/18 cases. The replay readiness result remains 4 `PROVEN`, 14
`NO_EVIDENCE`, 0 `BROKEN`: calibration is no longer the gap, but missing
four-book/source/peak evidence is not fabricated. This repair therefore does
not turn the archive into a profitability claim.

## Safety

The builder and artifacts are paper/shadow-only. This repair does not enable or
change live trading, Telegram, risk, or orders. It does not prove profitability.
