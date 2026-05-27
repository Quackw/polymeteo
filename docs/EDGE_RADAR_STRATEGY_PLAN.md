# EDGE RADAR: план расширения стратегий

EDGE RADAR - это наш постоянный конвейер поиска торгового edge в погодных рынках. Цель: расширяться быстро, но не покупать мусор. Любая новая идея проходит один и тот же путь: история -> shadow -> operator lesson -> micro-live -> масштабирование.

## Запоминаемая формула

**Найти перекос рынка, доказать на истории, записать в shadow, пустить в micro-live только сильный класс.**

## Ступень 1. Исторический радар

Что делаем:

1. Берём уже накопленные weather/history/market/replay логи.
2. Строим strategy cards по каждому классу:
   - `NO_upper_neighbor_overpriced`
   - `cheap_tail_NO`
   - `post_peak_decay_NO`
   - `boundary_rounding_trap`
   - `stale_favorite_fade`
   - `market_lag_after_new_max`
   - `confirmed_bucket_lag_after_official_print`
   - `YES_LR_breakout`
   - `convert_neg_risk`
3. Для каждого класса считаем:
   - сколько сигналов есть;
   - сколько закрыто;
   - win rate;
   - PnL/ROI, где возможно;
   - города-лидеры;
   - блокеры данных;
   - статус допуска.

Выход: `reports/analysis/edge_radar_historical_strategy_lab.json` и `.md`.

## Ступень 2. Shadow expansion

Что делаем:

1. Каждый live/paper цикл пишет не только выбранные сделки, но и почти-сделки.
2. Для каждой почти-сделки фиксируем:
   - город;
   - bucket/strike;
   - сторона YES/NO;
   - market probability;
   - our probability;
   - edge;
   - цена;
   - gate/blocker;
   - класс стратегии;
   - итоговый closeout label.
3. Если сделка не прошла, это всё равно обучающий кейс.

Выход: растущий `shadow_learning_firehose` и операторские lessons.

## Ступень 3. Promotion review

Новая стратегия может подняться выше только если есть доказательства:

- минимум 25 закрытых shadow-сигналов для live-micro;
- win rate не ниже 65% для NO-классов;
- положительный sanity PnL;
- нет критичного source/finality конфликта;
- CLOB цена свежая и исполнима;
- стратегия не зависит от ручного угадывания.

Если данных меньше, статус остаётся `shadow_only` или `collect_more`.

## Ступень 4. Micro-live

Разрешённые условия:

- только маленький размер;
- только стратегия с доказанным классом;
- только после `good_trade_detector`;
- только если min order проходит;
- только если цена не убежала;
- только если город/рынок не в degraded state.

Сейчас приоритет live-класса: **NO по переоценённому бакету**. YES LR и convert сначала остаются shadow/dry-run.

## Ступень 5. Convert / neg-risk

Convert не включается в live до отдельного dry-run:

1. Снять child markets и token ids.
2. Проверить balances.
3. Смоделировать split/merge/convert до и после.
4. Проверить комиссии, min sizes и неочевидные блокировки.
5. Только после этого делать отдельный micro-live passport.

## Что ищем срочно

1. Дешёвый NO, где рынок слишком уверен в точном бакете.
2. Верхний сосед после stall/плато.
3. Post-peak NO, когда новый максимум физически маловероятен.
4. Boundary trap, где рынок не учитывает округление/settlement source.
5. Stale favorite, где фаворит рынка остался старым после нового факта.
6. Market lag, где рынок поздно переоценивает новый максимум.
7. Confirmed bucket lag, где официальный station bucket уже напечатан, а YES на этот точный bucket ещё дешёвый.

## Главная метрика

Не exact temperature hit rate. Главная метрика EDGE RADAR:

- сколько плохих YES мы избежали;
- сколько NO выиграли;
- сколько дешёвых хвостов сработали;
- где рынок опоздал;
- где рынок был прав раньше нас;
- PnL/ROI по закрытым shadow/live-кейсам.
