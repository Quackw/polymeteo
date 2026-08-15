# Сеул / RKSI — 2026-08-14, перевороты 30/31 и верхний сдвиг

## Что проверяем

**Утверждение:** система поймала победившие YES30 до их финальной переоценки.

**Вердикт: CONTRADICTED.** Позиции были в YES32 и YES33. YES32 дал реальный
paper TP90 на промежуточном движении, но победившие 30°C не были куплены.

## Доказательства

- Polymarket capture около `10:05Z`: 30°C displayed99.2%; график показывает
  многочисленные пересечения линий 30/31.
- Source-authority audit `09:58Z`: exact RKSI identity, authorized=operational
  max30, verdict `GREEN`.
- Reprice lab: YES32 entry по11¢ в `2026-08-13T19:30:47Z`; TP90 по22.88¢
  `2026-08-14T01:05:56Z`, `+$0.9553`; later hold mark `-$1.03586`.
- YES33 entry по6.401¢, last proven mark `-$1.03196`.
- Atomic book `00:00:58Z`: YES30 bid/ask `37/40¢`, `$1` даёт2.5 shares и
  не выполняет minimum5 shares. Это ранняя книга до физического max30.

## Что происходило

| UTC / Seoul | Знаемо тогда | Рынок / действие | Класс |
|---|---|---|---|
| Aug13 19:30 / Aug14 04:30 | max26, P32 `28.15%` | YES32 paper по11¢ | Corroborated / high |
| Aug14 00:00 / 09:00 | current/max27 | YES30 40¢; `$1` min size не выполняет | Corroborated / high |
| 01:05 / 10:05 | промежуточный reprice32 | TP90 YES32 `+$0.9553` | Corroborated / high |
| by09:58 / 18:58 | authority GREEN max30 | 30°C near100%; позиции30 нет | Corroborated / high |

Первый authoritative receipt30 и первая post-reach книга30 отсутствуют;
исполняемый выигрышный вход после достижения остаётся недоказанным.

## Альтернативные объяснения

1. Probability surface снова была сдвинута вверх и предпочла32/33 — хорошо
   поддержано фактическими позициями.
2. К моменту authoritative max30 рынок уже не давал минимальный дешёвый ордер —
   возможно; нужен same-generation book после receipt.
3. Часть 30/31 crossing — тонкий рынок, а не погода — возможно; cursor clocks
   и trade tape отсутствуют.

## Три преимущества

| Edge | Есть? | Доказательство | Failure |
|---|---|---|---|
| Weather | no for winner | authority max30, но выбраны32/33 | upper-bias |
| Timing | unknown for30 | receipt-time не восстановлен | evidence gap |
| Execution | yes for32; unknown for30 | YES32 paper fill/TP proven | winner post-hit book missing |

## Что взяли и упустили

- YES32: **captured and executable transient reprice**.
- YES30: **indeterminate winner miss**; selection miss proven, profit
  counterfactual unproven.
- YES33: adverse upper exposure.
- TP90 YES32 и HOLD32 — альтернативные результаты одной entry group.

## Связь с прошлыми случаями

Fingerprint: `coastal plateau / settlement observation / calibration upper
bias / transient hotter TP / final reached bucket absent`.

С `SEOUL_2026-08-11_SOURCE_LAG_UPPER_BIAS_33C.md` механизм совпадает по
station, upper-bias и отсутствию финальной более холодной корзины. В когорте
двух reviewed Seoul upper-bias days механизм повторён `2/2`.

## Проверка прежнего исправления

Reached-bucket priority не получает credit: нет позиции30 и нет post-receipt
book. Repair status `forward_pending`. Settlement identity safeguard сработал
и не должен ослабляться.

## Следующий честный тест

Сохранять first authoritative max receipt и полный winner/+1/+2 book в той же
generation. Успех: receiver оценивает30 до исчезновения min-size book и не
открывает overlapping32/33 без station-day netting.

## Статус

`partial`: reversals и paper32 доказаны; winner30 execution и official pending.
