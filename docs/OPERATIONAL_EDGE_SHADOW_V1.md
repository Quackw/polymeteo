# OPERATIONAL_EDGE_SHADOW_V1

Статус: `ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE`.

## Что измеряет слой

Слой проверяет единственную гипотезу: даёт ли оперативное подтверждение нового максимума более ранний и более выгодный исполнимый вход, чем обычное строгое подтверждение. Для одного `station + local_date + reached X + exact token X+1` создаются две независимые бумажные ветки:

- `FAST` фиксирует уже причинно сохранённый стакан оперативного события;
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
- causal input: `/opt/weather-hunt/state/server68/outputs/station_max_jump_atomic_v1/captures`;
- output: `/opt/weather-hunt/state/server68/outputs/operational_edge_shadow_v1/`.

Текущая forward boundary: `OPERATIONAL_EDGE_SHADOW_V1_20260825T140000Z`.
События до неё, включая CYYZ, SAEZ и KMIA, разрешены только как диагностика и
не засчитываются как результат эксперимента.

`input_coverage` обязан доказать существование каждого настроенного каталога и
нулевое число post-boundary карточек без exact `source_request_id` bundle. При
нарушении слой и общий health получают `BROKEN`; отсутствие входа больше не
может молча выглядеть как здоровый пустой цикл.

До первого естественного события реализация может быть технически активна, но итог гипотезы остаётся `NEEDS_EVIDENCE`.
