# Singapore / WSSS — 2026-08-14, TP на32 перед финальным33

## Что проверяем

**Утверждение:** Polymeteo исполнимо поймал промежуточную переоценку достигнутой
32°C до того, как максимум и рынок перевернулись на33°C.

**Вердикт: PROVEN** для transient paper reprice и TP25/TP50. Это не доказанная
official прибыль: финальный лидер сейчас33°C, settlement authority позднее
стал `NO_EVIDENCE`.

## Доказательства

- Polymarket capture около `10:07Z`: 33°C displayed99.8%; линия имела несколько
  заметных откатов перед финальным ростом.
- YES32 `PRICE_RECHECK_REACHED` entry `04:10:41Z`, bid/ask16/17¢, 5.88 shares,
  min size выполнен, authority GREEN max32.
- TP25 `04:30:54Z` по27¢: `+$0.48876529`; TP50 `04:40:56Z` по28¢:
  `+$0.54626882`. Это альтернативные exits.
- Later station context: operational max33 около `06:51Z`; source-authority
  audit к `09:58Z` — `NO_EVIDENCE`, stale settlement disagreement.
- Early YES33 book `00:01Z` bid/ask36/39¢; `$1` даёт2.56 shares и не проходит
  minimum5.

## Что происходило

| UTC / Singapore | Знаемо тогда | Рынок / действие | Класс |
|---|---|---|---|
| 00:01 / 08:01 | max29, morning build | YES33 ask39¢; `$1` min unmet | Corroborated / high |
| 04:10 / 12:10 | reached32 GREEN, P32 `35.30%` | YES32 по17¢ | Corroborated / high |
| 04:30–04:40 / 12:30–12:40 | рынок переоценил32 | TP25/TP50 proven | Corroborated / high |
| about06:51 /14:51 | operational max advanced33 | 32 thesis changed | Corroborated / medium |
| 10:07 /18:07 | graph33 near100 | official authority unresolved | Observed / high |

## Альтернативные объяснения

1. Настоящий max advance32→33 вызвал финальный flip — основной вариант.
2. WU intraday/daily conflict мог временно искажать33 — остаётся возможным до
   official settlement.
3. Графические откаты могли быть thin-book trades; TP receipts всё равно
   используют executable bid VWAP.

## Три преимущества

| Edge | Есть? | Доказательство | Failure |
|---|---|---|---|
| Weather | yes for reached32, unknown final | GREEN max32 at entry | later source conflict |
| Timing | yes for transient | entry preceded TP repricing | 33 switch not captured |
| Execution | yes | min size, fee, VWAP stored | paper only |

## Что взяли и упустили

- 32°C: **captured and executable** transient opportunity.
- 33°C: no position; early `$1` was below min size, post-hit execution unknown.
- HOLD32 cannot be valued from stale `05:31Z` mark after graph later shows32
  below1%; only realized TP receipts remain clean evidence.

## Связь с прошлыми случаями

Fingerprint: `reached bucket / source conflict / adjacent flip / realized TP /
official winner different`.

WSSS Aug4 and Aug12 share the 32/33 source-conflict mechanism. With Aug14 this
is `3/3` comparable reviewed WSSS source-conflict days. Это повторение, не
единичная аномалия.

## Проверка прежнего исправления

Reached receiver is `supported` for transient32 movement. Max-advance switch
is `ambiguous`: source authority broke later, so automatic33 entry would have
violated a correct safeguard.

## Следующий честный тест

Keep a frozen transient-TP lane and a separate max-advance lane. Success:
positive realized TP after costs plus no new positive entry when settlement
authority is not GREEN. Never net TP32 and hypothetical33 as independent bets.

## Статус

`partial`: paper TP proven; final official bucket pending and source-conflicted.
