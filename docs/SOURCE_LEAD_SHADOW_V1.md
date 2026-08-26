# SOURCE_LEAD_SHADOW_V1

Статус: **ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE**  
Activation boundary: `SOURCE_LEAD_CAUSAL_MODEL_BRIDGE_V1_20260826T033000Z`.

## Что проверяет слой

Слой проверяет отдельную гипотезу и не заменяет `Transition V2`:

1. точный event/date contract доказывает официальный provider/station/unit;
2. официальный контур держит `official_reached = X`;
3. доказанный operational source раньше видит ровно `X+1`;
4. создаётся `LEADING_NEXT_DEGREE_SIGNAL`;
5. target равен строго `official_reached + 1`, то есть самому leading-градусу;
6. из неизменяемого `FAST_OPEN` берётся книга только exact token этой ступени;
7. используется уже существовавшая к этому времени FULL-карточка для перехода `X → X+1`;
8. paper-entry проходит прежние value, depth, fee, min-size и `$1` правила;
9. отдельно измеряются `T_operational`, `T_official`, `T_market` и три лага.

Слой не имеет права покупать `leading + 1`. Если exact `official + 1` отсутствует,
результат — `EXACT_NEXT_MARKET_MISSING`, без fallback.

## Изоляция

- contract: `config/source_lead_shadow_v1.json`;
- core: `core/source_lead_shadow_v1.py`;
- runner: `work/run_source_lead_shadow_v1.py`;
- state: `/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1/`;
- report: `/opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1/`;
- main reached/owner/position/PnL mutations: `0`;
- live/orders/risk/Telegram: выключены.

Overlap с normal Transition V2 сохраняется, но shadow PnL не входит в основной
PnL и не удваивается.

## Причинный модельный мост

Проверка 26 августа доказала, что текущие азиатские divergence-события не
имели FULL-карточек не из-за фильтров: основной atomic request producer
охватывал другой официальный station set. Поэтому добавлен отдельный
shadow-only producer `source_lead_causal_model_v1`.

Он при естественном повышении AUTHORITATIVE `X-1 → X` замораживает FULL и
SIMPLIFIED из уже существующего atomic probability passport. Карточка хранит
`station/date/generation/token`, `atomic_capture_id` и
`transition_evaluation_id`. FAST-слой позже принимает её только если она
существовала до `FAST_OPEN` и exact token совпадает. Нельзя искать позднюю
карточку, соседний token или восстанавливать модель задним числом.

Первое значение station-day после boundary — только baseline. Не соседний
скачок и неполный atomic snapshot закрываются без карточки. Производитель
изолирован от main owner/position/PnL и имеет ноль торговых mutations.

## Источники

Контракт допускает `WU`, `METAR`, `NOAA_RAW`, но это не делает их доказанными
автоматически. На activation boundary причинный upstream divergence имеет
доказанный FAST identity только для WU. METAR/NOAA_RAW останутся без сигнала,
пока не появится равноценный exact event/date/station/unit/timestamp поток.

## Значимое движение рынка

До начала forward-наблюдения заморожен исследовательский порог: рост exact-token
best ask не менее чем на `0.10` от первой leading-книги. Он определяет только
`T_market`, не влияет на вход, модель или TP.

## Когда можно делать вывод

Исторические случаи не пересчитываются. Нужна повторяемая выборка независимых
`station + local_date + event`. До этого прибыльность и преимущество источника
не доказаны.
