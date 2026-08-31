# Source Divergence Shadow V1

## Назначение

Отдельный forward-only наблюдательный слой измеряет случаи, когда WU раньше
официального источника конкретного рынка видит более высокий дневной максимум.
Он не является частью Transition V2 и не меняет торговые решения.

Boundary: `SOURCE_DIVERGENCE_SHADOW_V1_20260825T143100Z`.

## Identity contract

Перед открытием события одновременно доказываются:

- FAST: `provider=WU + station + variable=daily_max_temperature + unit + local_date`;
- AUTHORITATIVE: exact Polymarket event contract, provider, station, variable,
  unit и local date;
- exact event slug и contract hash.

Недоказанная identity получает `SOURCE_IDENTITY_UNPROVEN`. Несовпавший
провайдер не становится authoritative автоматически.

FAST дополнительно требует доказанный source timestamp (`obs_epoch`) и его
совпадение с `observed_at_utc`. Неполный FAST receipt получает точный статус
`FAST_SOURCE_IDENTITY_UNPROVEN`; raw evidence сохраняется, proof-case не
открывается.

Сравнение допускается только при одной station/date/variable/unit и доказанной
market bucket semantics. Сейчас доказательным является exact
`reported_whole_degree`; иная или недоказанная логика округления получает
`VALUE_SEMANTICS_UNPROVEN`.

## Изоляция

Собственные writable targets:

- `state.json`;
- `receipts.jsonl`;
- `lifecycle.jsonl`;
- `latest.json`;
- `daily_latest.md`.

Основной paper state, owners, positions и PnL не являются writable targets.

## Событие и стакан

При `FAST max > AUTHORITATIVE max` слой снимает новые exact-token книги для:

- текущего authoritative уровня;
- уровня FAST;
- следующего уровня после FAST.

Неполный набор корзин или стаканов не открывает divergence-событие. Для каждого
snapshot сохраняются bid/ask, обе глубины, полные уровни, minimum size, tick,
exchange timestamp и book hash.

Lifecycle: `OPEN → PENDING → CONFIRMED/REJECTED`. Для CONFIRMED сохраняется
`fast_lead_seconds`. Экономика всегда маркируется `SHADOW ONLY`.

Независимая единица — `station + local_date + event_slug`. Повторное FAST
обновление сохраняется в `fast_updates` как raw diagnostic evidence и не
создаёт второй доказательный случай.

## Safety

Transition V2 influence, reached/P(next), model, calibration, thresholds,
buckets, sizing, TP, owner, main lifecycle, PnL, live, orders, risk и Telegram:
без изменений. Trading mutations: `0`.
