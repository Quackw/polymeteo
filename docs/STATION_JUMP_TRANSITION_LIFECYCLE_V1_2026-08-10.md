# Station-jump transition lifecycle v1

## Что ремонтирует этот контур

Run-matched formula v3 оценивает вероятность **конечного точного максимума**.
Она не отвечает на другой вопрос: достигнет ли температура следующей корзины
и появится ли после этого реальный bid, позволяющий закрыть позицию с прибылью.
Подмена этих вероятностей создавала красивые research edges, но не доказанные
внутридневные сделки.

`station_jump_transition_lifecycle_v1` строит отдельную forward-paper выборку:

1. получает только новый, не существовавший до activation boundary
   `JUMP_PLUS_1_YES` receipt for the next contiguous listed market bucket
   (which can span more than one numeric degree on 2°F or boundary markets);
2. требует точный station/date/token, исполнимый $1 ask, exchange minimum,
   исходный bid и фазу before/expected peak; варианты `HEATING_CONTINUES` и
   `HEATING_LIMITED` считаются отдельно, а cooling по-прежнему отклоняется;
3. не использует terminal exact-bucket probability как разрешение на вход;
4. на каждом свежем atomic generation проверяет доказанный station-day max и
   тот же token book;
5. закрывает бумажную позицию по заранее замороженному правилу
   `FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1`: только после достижения градуса,
   только по полной bid-depth и только если чистый PnL после обеих комиссий не
   меньше 25% входной стоимости;
6. если TP25 не доказан, ждёт официальный payout того же frozen token.

## Что теперь видно

- активные и закрытые forward-paper позиции;
- причина каждого отказа до входа;
- первый причинный момент достижения следующего градуса;
- фактический bid, глубина, комиссия и paper-exit PnL;
- hit-rate через 15/30/60 минут только при наличии наблюдения после дедлайна;
- отдельный promotion gate: минимум 20 закрытий, три даты, пять causal hits и
  положительный результат без крупнейшего случая.

Короткий экран:
`outputs/station_jump_transition_lifecycle_v1/latest.md`. Его summary также
попадает в research-раздел единой operator paper панели, но не смешивается с
strict позициями и canonical PnL.

## Что намеренно не меняется

- Airport Transition formula и её строгие фильтры;
- run-matched terminal calibration v3;
- live, orders, risk и Telegram;
- официальная бухгалтерия основного контура.

Этот observer не обещает прибыль. Он создаёт именно то доказательство, которого
не хватало для продвижения внутридневней стратегии: `состояние до скачка ->
достигнутый градус -> исполнимый bid -> результат после затрат`.

## Runtime budget repair 2026-08-11

Production-shaped state required 5.5–7.7 CPU-seconds per pass. The original
combination `CPUQuota=8%` and `TimeoutStartSec=60` allowed only 4.8 CPU-seconds,
so systemd terminated every otherwise healthy run exactly at the deadline.
The isolated paper observer now uses `CPUQuota=15%` and
`TimeoutStartSec=120`, providing 18 CPU-seconds of bounded capacity. Manual
and natural timer canaries completed in 36–51 wall seconds with 71–77 MiB RSS,
zero swap, status 0, and no live/order/risk/Telegram change.
