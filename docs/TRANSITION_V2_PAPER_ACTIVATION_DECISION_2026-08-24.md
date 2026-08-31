# Transition V2 paper activation decision — 2026-08-24

## Простой итог

Transition V2 готов к следующему техническому этапу — построению одной
естественной paper-canary под отдельной forward-only границей. Общую paper-
когорту включать пока нельзя: наблюдательный контур заканчивается до назначения
экономического владельца и естественного paper lifecycle.

Это не проблема погодной формулы. FULL/SIMPLIFIED, exact-next, причинный стакан,
оценка исполнимости и строгая техническая цепочка уже наблюдаются. Не хватает
одного явного моста:

`одобренная FULL_CONTROL карточка → single owner → paper fill → mark/TP/closeout`.

SIMPLIFIED_SHADOW остаётся отдельной альтернативой и не складывается с FULL.

## Исправленный отчёт готовности

В `core/transition_calibration_frozen_report_v1.py` две исторические оговорки
печатались безусловно: «только одна календарная дата» и «меньше 20 station-day».
Это противоречило текущему архиву. Теперь оговорки зависят от фактического
покрытия, а coverage явно показывает число station-day и календарных дат.

Frozen checkpoint с cutoff `2026-08-24T14:12:00Z` после исправления:

- checkpoint: `READY_FOR_OPERATOR_REVIEW`;
- official independent station-day: `113`;
- causal market + official station-day: `67`;
- shadow economics station-day: `67`;
- календарных дат: `3`;
- accepted edge: `483`;
- calibrated validation station-day: `69`;
- checkpoint id:
  `1481b362ab08702f04e89e93c11a96839d8bc61d27d584b8e30bce8591012241`.

## Что показывают наблюдения

Это только counterfactual hold, а не позиции и не realized paper PnL.

- FULL_CONTROL: `67` независимых station-day, `61/67` достигли target,
  hit rate `91.04%`;
- SIMPLIFIED_SHADOW: `66` независимых station-day, `61/66`, hit rate `92.42%`;
- модели являются альтернативами и не складываются;
- период пока узкий: только `3` календарные даты;
- официальная прибыль и реальный paper lifecycle этим не доказаны.

Strict forward causal chain после технической boundary отдельно доказана `2/2`
быстрее пяти минут. Это подтверждает доставку данных, но не заменяет paper fill.

## Dale Proof

### PROVEN

- strict forward causal chain `2/2` работает быстрее пяти минут;
- текущий checkpoint превысил заранее установленный минимум `20` и готов для
  операторского обзора;
- FULL/SIMPLIFIED, exact causal book, fee/value observation и isolated Canary 2
  имеют тестовые доказательства;
- полный suite: `6096 passed`, `29 skipped`, `180 subtests`, failures `0`;
- изменение отчёта не меняет модель, owner, позиции или исполнение.

### PARTIAL

- наблюдательная экономика выглядит сильной, но покрывает только три даты и не
  является настоящими paper-позициями;
- isolated Canary 2 доказывает механику на fixture, но не естественный runtime
  lifecycle.

### UNPROVEN

- естественное назначение одного Transition V2 owner;
- настоящий forward paper fill и сопровождение mark/TP/official closeout;
- realized paper PnL новой стратегии;
- прибыльность после достаточно длинного forward-периода.

### CONTRADICTED

- утверждение, что текущий runtime уже способен автоматически открыть
  естественную Transition V2 paper-позицию: owning readiness module прямо
  останавливается до owner assignment/paper execution, а все текущие карточки
  имеют `economic_action=NONE` и `paper_entry_allowed=false`.

## Решение

Вердикт: `READY_FOR_SINGLE_NATURAL_PAPER_CANARY_BUILD`.

Следующий отдельный этап должен:

1. использовать только FULL_CONTROL как единственную экономическую линию;
2. оставить SIMPLIFIED_SHADOW read-only альтернативой;
3. принимать только новую eligible карточку после новой timestamped boundary;
4. назначать ровно одного owner на station-day;
5. использовать уже сохранённый exact causal book без позднего fallback;
6. применять действующие sizing/minimum-order/risk-cap правила без изменения;
7. создать одну paper-only позицию и провести её через mark/TP/official closeout;
8. не отправлять реальные заявки и не включать live/risk/Telegram;
9. иметь backup, rollback, targeted/full tests и два технических canary до
   естественного события.

Полную paper-когорту можно обсуждать только после успешного естественного
lifecycle. Исторические cases и сегодняшняя shadow-экономика не засчитываются
как результат новой paper-границы.

