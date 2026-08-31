# OPERATIONAL_EDGE_SHADOW_V1

Статус: `ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE`.

## Что измеряет слой

Слой проверяет единственную гипотезу: даёт ли оперативное подтверждение нового максимума более ранний и более выгодный исполнимый вход, чем обычное строгое подтверждение. Для одного `station + local_date + reached X + exact token X+1` создаются две независимые бумажные ветки:

- `FAST` принимает только `proof_eligible` событие из
  `source_divergence_shadow_v1` и фиксирует его неизменяемый `FAST_OPEN` стакан;
- `CONTROL` ждёт строгого подтверждения того же X и только затем запрашивает новый реальный стакан того же exact token.

Модель и правила исполнения заморожены по FAST-карточке для обеих веток. CONTROL не может использовать FAST-стакан, соседний token или поздний fallback.

## Независимость и статистика

Главная единица доказательства — `station-day`. Внутри дня могут сохраняться несколько переходов, но независимой статистической строкой считается только первая валидная пара. Первые выводы запрещены до 30 station-day; нормальная первая выборка — 50–100.

Отдельно сохраняются lead time, цены и глубина FAST/CONTROL, комиссии, minimum size, realized TP, open mark и официальный settlement. `FAST_UNCONFIRMED` измеряет цену ложных или неподтверждённых оперативных событий.

## Границы безопасности

Слой forward-only и имеет собственное состояние, журнал, health и ежедневный отчёт. Он не меняет основной paper PnL, owners, `OWNER_BLOCKED_SHADOW`, модель, корзины, sizing или TP. Live trading, orders, production risk и Telegram остаются выключенными.

## Runtime

- contract: `config/operational_edge_shadow_v1.json`;
- core: `core/operational_edge_shadow_v1.py`;
- runner: `work/run_operational_edge_shadow_v1.py`;
- timer: `weather-operational-edge-shadow-v1.timer`;
- FAST input: `/opt/weather-hunt/state/server68/outputs/source_divergence_shadow_v1/state.json`;
- causal model input: Canary 1 card, которая уже существовала не позже
  `FAST_OPEN` и совпала по `station/date/reached/target/token`;
- output: `/opt/weather-hunt/state/server68/outputs/operational_edge_shadow_v1/`.

Текущая forward boundary:
`OPERATIONAL_EDGE_DIVERGENCE_BRIDGE_V1_20260825T173000Z`.
События и 35 legacy Canary отказов до неё разрешены только как диагностика и
не засчитываются как результат эксперимента. Более поздняя модельная карточка
не может быть перенесена назад к FAST-снимку; до пяти минут разрешено только
дождаться доставки карточки, чей собственный causal clock уже не позже
`FAST_OPEN`.

`input_coverage` обязан доказать наличие divergence-state и model-card journal,
а также отдельно показать proof events, causal model matches, bounded delivery
pending и окончательное отсутствие модели на FAST-clock. Legacy Canary stream
больше не является FAST-входом.

До первого естественного события реализация может быть технически активна, но итог гипотезы остаётся `NEEDS_EVIDENCE`.
