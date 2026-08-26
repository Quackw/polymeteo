# Source Lead Causal Model Bridge V1 — 2026-08-26

Статус: **INSTALLED / ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE**  
Boundary: `SOURCE_LEAD_CAUSAL_MODEL_BRIDGE_V1_20260826T033000Z`.

## Найденная причина

У `source_divergence_shadow_v1` были доказанные source identities и причинные
FAST_OPEN books. Но у 10 из 10 текущих азиатских событий отсутствовала
существовавшая до FAST_OPEN FULL-карточка. Canary journal содержал ноль
station/date совпадений: его официальный station producer не охватывал эти
рынки. Это был разрыв между наблюдательными слоями, а не жёсткий value-фильтр.

## Ремонт

Добавлен отдельный `source_lead_causal_model_v1`:

1. наблюдает доказанное естественное повышение AUTHORITATIVE на один градус;
2. требует exact `station + local_date + generation` в atomic passport;
3. требует complete source clocks и точный `X+1` token;
4. на этом неизменяемом snapshot считает прежние FULL/SIMPLIFIED формулы;
5. сохраняет причинную карточку до возможного будущего FAST_OPEN;
6. downstream принимает только карточку с тем же station/date/reached/target/token
   и обоими model clocks не позже FAST_OPEN;
7. FAST использует только свой исходный exact-token FAST_OPEN book.

Ни поздняя модель, ни поздний стакан, ни соседний token не допускаются.
Первое значение после boundary — baseline, исторические события не backfill.

## Изоляция

- основной Transition V2 не изменён;
- формулы, thresholds, basket selection, sizing, TP и owners не изменены;
- main position/PnL mutations: `0`;
- live/orders/risk/Telegram: выключены;
- новый слой пишет только собственные state/receipts/report.

## Что ещё не доказано

Установка доказывает технический путь и fail-closed тесты. Преимущество FAST
над CONTROL и прибыль не доказаны до новых независимых forward station-days.

## Installation proof

- Git commit: `fbac60f8` (предыдущие части ремонта: `6ac67ce9`, `bda99f05`);
- focused: `16 passed`;
- full suite: `6221 passed`, `29 skipped`, `180` subtests;
- Server68 runtime identity: `278/278 PROVEN`;
- producer/consumer input coverage: `PROVEN`;
- timers: каждую минуту в `:20` и `:50`, без ожидания чужих oneshot jobs;
- `systemctl --failed`: `0`;
- backup: `/opt/weather-hunt/backups/source-lead-causal-model-bridge-v1-20260826T033000Z`.
