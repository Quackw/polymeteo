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
5. writes one error row per station-day atomically;
6. records missing/conflicted sources as `NO_EVIDENCE` instead of training on
   a proxy.

Ordinary airports use the WU airport-history surface declared by the market.
Hong Kong uses only HKO Daily Extract `Absolute Daily Max`. VHHH is not used as
HKO truth. Shenzhen/ZGSZ remains excluded because its declared WU page resolves
to Lau Fau Shan rather than a proven airport observation.

## Verified local artifact

- 45 station files;
- 1,113 unique station-day rows;
- zero duplicate keys;
- zero forecast-availability violations against station-local midnight;
- zero arithmetic inconsistencies;
- all rows identify `aifs|ifs` and preserve source hashes;
- 45 of 48 model-history stations have source-aligned calibration rows;
- LTFM and UUWW remain `NO_EVIDENCE` because their official contract is NOAA
  WRH rather than WU;
- ZGSZ remains `NO_EVIDENCE` because settlement-source identity is conflicted.

For the 18 screenshot control cases, compatible causal calibration is now
available for 15 cases. The two UUWW cases and one ZGSZ case remain explicitly
unsupported. This repairs only the calibration boundary; it does not fabricate
the missing four-book/model/source generations needed for a full causal replay.

## Safety

The builder and artifacts are paper/shadow-only. This repair does not enable or
change live trading, Telegram, risk, or orders. It does not prove profitability.
