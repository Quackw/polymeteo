# SUPERSEDED preliminary — Singapore / WSSS, adverse NO33

> Этот ранний черновик сохранён как audit trail и **не является каноническим
> выводом**. Он был составлен до чтения полного
> `CAUSAL_TRANSACTION_ORCHESTRATOR_V1` state и ошибочно утверждал, что YES33
> не был открыт. Свежий primary state доказал causal entry 5 YES33 по25¢ и
> один TP receipt по97¢ с `+$3.54585` после fees. Канонический разбор:
> `SINGAPORE_2026-08-19_CAUSAL_33C_CAPTURE_TRANSIENT_32C_TP.md`.
>
> Полезная часть этого черновика остаётся действительной: отдельный adverse
> NO33 действительно показывает overlap разных producers. Его нельзя net/sum
> с causal YES33 или другими WSSS19 legs.

## Что проверяем

**Утверждение:** Polymeteo увидел переход достигнутых 32°C в финальные 33°C и
создал исполнимую paper-позицию на правильной стороне до рыночного движения.

**Вердикт: CONTRADICTED.** Система сохранила причинную погоду и стаканы, но
правильный YES33 не открыла. При max/current 32°C она, наоборот, открыла NO33
по 3¢. На скриншоте 33°C отображается 99.8%, однако официальный settlement ещё
не опубликован, поэтому это доказанный adverse mark/path, а не официальный PnL.

## Доказательства

- В `23:55:56Z` (`07:55` Singapore) открыт YES29 по `2.941176¢`: модели
  давали tmax около 28.8–29.2°C, хотя город только входил в morning build.
- К `04:30Z` settlement/aviation station WSSS уже сохранила high-water 32°C.
- В `06:15:54Z` (`14:15` Singapore), при current/max 32°C, открыт NO33 по
  `3¢`, 33.33 shares, fee `$0.0485`. Weather facts: `near_peak`, remaining gain
  `0.7°C`, source grade C, observation age 45.47 min.
- Ранний YES33 в сохранённом стакане `00:01:08Z` имел bid/ask `8/10¢`, ask
  depth `$10,638.80`; `$1` давал 10 shares и проходил minimum 5. Но тогда
  max был только 29°C: это исполнимое окно, не доказанный causal entry.
- Поздний скрин показывает 32°C после роста примерно к 85% обнулившимся, а
  обзор — 33°C `99.8%` после позднего скачка почти от 20% к 100%.
- Official closeout passport WSSS19 пока `NO_EVIDENCE`: collection not due,
  finalized source and official payout отсутствуют.

## Хронология

| UTC / Singapore | Что было известно | Рынок / действие | Класс |
|---|---|---|---|
| 23:55 / 07:55 | max29, current28, morning build | paper YES29 ~2.94¢ | Corroborated / high |
| 00:01 / 08:01 | max29; продолжение дня впереди | YES33 bid/ask8/10¢, executable | Corroborated / high |
| 04:30 / 12:30 | WSSS high-water32 | точная цена YES33 в этом снимке не извлечена | Corroborated / medium |
| 06:15 / 14:15 | current/max32, stale 45m, remaining gain0.7 | paper **NO33** 3¢ | Corroborated / high |
| 09:24 / 17:24 | график:33 displayed99.8%,32 collapsed | official settlement pending | Observed / high |

## Почему пропустили

Это не minimum-order и не отсутствие данных. Архитектурная ошибка — модельный
terminal/upper-NO вывод пересилил достигнутый high-water и городской
rain/reheat риск. Система решила «32°C почти финал, отменяем верхний хвост» и
купила NO33, хотя именно соседний 33°C оставался главным переходным риском.

## Альтернативные объяснения

1. 33°C действительно достигнут WSSS и вызвал финальный flip — основной
   вариант, но ждём official daily history.
2. Polymarket мог переоценить provisional station print, а официальный итог
   позже отличится — поэтому official PnL не объявляем.
3. Ранний 10¢ YES33 мог быть обычной дешёвой лотереей: в 08:01 causal heating
   evidence для 29→33 ещё не доказан.

## Три edge

| Edge | Вердикт | Почему |
|---|---|---|
| Weather | PARTIAL | max32 proven; причинный переход 32→33 до market jump ещё не восстановлен |
| Timing | NO_EVIDENCE | раннее 10¢ окно было до достаточного сигнала; цена при causal max32 неизвестна |
| Execution | PROVEN early only | YES33 10¢, depth и minimum5 доказаны в 08:01; поздний вход не доказан |

## Сравнение с прошлыми случаями

Это повтор WSSS Aug4/Aug12/Aug14/Aug15: дождь/охлаждение или модельный plateau
не гарантируют конец дневного максимума, а соседний 33°C способен забрать
финал после лидерства 32°C. Новый элемент — теперь сохранён фактический
противоположный paper-вход NO33, то есть сбой проявился не только как пропуск,
но как неправильная сторона риска.

## Что фиксируем в обучении

- reached32 в WSSS не должен автоматически разрешать upper-NO33;
- terminal/NO требует свежего наблюдения и городского rain/reheat veto;
- exact-next YES33 оценивается отдельной forward lane, но не покупается лишь
  потому, что утром стоил 10¢;
- одна station-day остаётся одним экономическим риском: YES29, hypothetical
  YES33 и NO33 нельзя складывать.

## Следующий честный тест

Frozen WSSS `reached32 -> exact-next33` shadow lane. Успех: после свежего max32
она фиксирует causal YES33 book, heating/reheat evidence и после-cost edge;
одновременно блокирует новый NO33, пока exact-next risk не опровергнут свежей
settlement-authorized погодой. Никаких live/orders/risk изменений.

## Статус

`partial`: архитектурный adverse side доказан; правильный causal YES33 entry и
official settlement пока не доказаны.
