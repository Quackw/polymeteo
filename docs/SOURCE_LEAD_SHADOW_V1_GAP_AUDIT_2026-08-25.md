# Official Source + Leading Signal V1 — gap-аудит

## Уже было доказано до новой boundary

- exact event/date source contract без city-level shortcut;
- authoritative reached изменяется только exact source из Rules;
- отдельный `source_divergence_shadow_v1` с WU identity и атомарными книгами;
- отдельный FAST/CONTROL эксперимент без влияния на основной PnL;
- fail-closed source, station, date, unit, rounding и token identity.

## Найденный смысловой gap

Старый `operational_edge_shadow_v1` отвечает на вопрос: «FAST уже увидел X —
стоит ли покупать X+1?». Поэтому его target равен `fast_value + 1`.

Новое ТЗ отвечает на другой вопрос: «official ещё X, FAST уже X+1 — можно ли
купить сам X+1 до official/market?». Эти результаты нельзя объединять.

## Сделано

Добавлен независимый `SOURCE_LEAD_SHADOW_V1`:

- `official_reached` копируется из доказанного authoritative event и остаётся
  неизменяемым внутри signal;
- leading event принимается только при точном `operational = official + 1`;
- target и exact token равны `official + 1`;
- FULL-карточка обязана соответствовать official X, target X+1 и существовать
  не позже `FAST_OPEN`;
- книга принадлежит только `FAST_OPEN` и exact token;
- соседний/поздний стакан не используется;
- overlap normal/shadow записывается, PnL не удваивается;
- `T_official`, `T_market`, TP, mark и official settlement разделены.

## Не объявлено доказанным

- нет forward-выборки после новой boundary;
- METAR и NOAA raw ещё не имеют подключённого равноценного causal upstream;
- торговое преимущество и прибыль пока не доказаны.

## Deployment proof

- Server68 timer: active; первый canary: success;
- runtime topology: `127` canonical matched, mismatch/not-registered `0/0`;
- runtime code identity: `274/274 PROVEN`;
- shared write targets: `0`; external side effects: `0`; failed units: `0`;
- main state: `46 owners / 46 positions` до и после, старых изменённых/потерянных `0`;
- backup: `/opt/weather-hunt/backups/source-lead-shadow-v1-20260825T193300Z`;
- первая forward-строка: `0 station-days / 0 signals / 0 entries`, без backfill.
