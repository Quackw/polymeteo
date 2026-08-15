# Hong Kong / HKO — 2026-08-14, floor30 против YES31

## Что проверяем

**Утверждение:** при HKO max30.7 система выбрала соответствующую floor-корзину
YES30 до финального движения.

**Вердикт: CONTRADICTED.** HKO identity и max30.7 были GREEN, но paper открыл
YES31. Он дал только частичный TP25 и затем упал почти в ноль; YES30 отсутствует.

## Доказательства

- Polymarket capture около `10:06Z`: 30°C displayed99.4%; график содержит
  повторные 30/31 crossings.
- HKO source audit `09:58Z`: official-live max30.7, verdict GREEN, no conflict.
- Reprice entry31 `2026-08-13T23:05:35Z`: bid/ask17/18¢, 5.56 shares,
  P31 `45.64%`, source receipt max30.7.
- Split TP25 sold 50% по26¢, net proceeds `$0.69550`; remaining mark at
  `09:56Z` gives total split mark `-$0.33494`; full HOLD mark `-$1.01989`.
- Atomic winner30 book at `00:00:45Z`: bid/ask32/33¢, `$1` gives3.03 shares,
  below minimum5. Exact minimum ticket would be about `$1.65` before fees.

## Что происходило

| UTC / Hong Kong | Знаемо тогда | Рынок / действие | Класс |
|---|---|---|---|
| Aug13 23:05 / Aug14 07:05 | HKO max30.7 GREEN; 31 interval `[31,32)` | YES31 paper по18¢ | Corroborated / high |
| 23:50 / 07:50 | transient31 reprice | половина закрыта по26¢ | Corroborated / high |
| Aug14 00:00 / 08:00 | HKO30.7 inside floor30 | YES30 ask33¢, `$1` min unmet | Corroborated / high |
| 09:56 / 17:56 | max30.7 unchanged | YES31 bid0.4¢; graph30 near100% | Corroborated / high |

## Альтернативные объяснения

1. Selector underweighted deterministic HKO floor semantics and overweighted
   probability31 — основной механизм.
2. YES30 не прошёл стандартный `$1` min-size, поэтому отдельная paper line не
   открылась — объясняет execution, но не выбор YES31 при known max30.7.

## Три преимущества

| Edge | Есть? | Доказательство | Failure |
|---|---|---|---|
| Weather | no for selected31 | official-live max30.7 already known | bucket logic/ranking |
| Timing | yes for data | HKO data была до входа | not converted to30 decision |
| Execution | yes for31; partial for30 | 31 min size; 30 needs >$1 | fixed-$1 limitation |

## Что взяли и упустили

- YES31 transient move: captured, partial TP executable.
- YES30 final leader: selection missed; exact `$1` counterfactual invalid due
  min size, but a slightly larger paper ticket was directionally available.
- Official settlement still pending; 30.7 live max is not final Daily Extract.

## Связь с прошлыми случаями

Fingerprint: `HKO official live / one_decimal_floor / upper adjacent selection /
partial TP / final lower bucket`.

`HONG_KONG_2026-08-03_LATE_REHEAT_28C.md` established the same floor semantics
and HKO-vs-VHHH safeguard. Current case is the first reviewed post-upgrade
counterexample where identity worked but ranking ignored the floor bucket:
`1/1` comparable post-upgrade HKO selection case, denominator too small.

## Проверка прежнего исправления

HKO source identity is `supported`; selection repair is `not_tested`. Keep the
HKO settlement source and never substitute VHHH.

## Следующий честный тест

Frozen shadow line: when HKO max lies inside floor bucket, compare floor YES
against +1 probability and executable minimum ticket. Success requires lower
station-day after-cost loss without weakening HKO identity or conflict gates.

## Статус

`partial`: source, paper31 and graph confirmed; official settlement pending.
