# Operational Edge causal-card schema V2 — 2026-08-26

Статус: **INSTALLED / FORWARD RESULT NEEDS EVIDENCE**  
Boundary: `OPERATIONAL_EDGE_CAUSAL_CARD_SCHEMA_V2_20260826T082000Z`.

## Найденный дефект

`source_lead_causal_model_v1` уже сохранял причинные FULL-карточки, но
`operational_edge_shadow_v1` читал только старую Canary-схему со `stages`.
Поэтому downstream показывал `causal_model_cards_matched=0`, даже когда
station/date/reached/target/token совпадали и все часы карточки были не позже
`FAST_OPEN`.

Контрольный read-only случай ZGSZ доказал разрыв формата: exact карточка
`31→32` с тем же token была записана в `05:26:16Z`, а `FAST_OPEN` — в
`05:26:19Z`. Старый consumer её не распознавал.

## Узкий ремонт

- runner получает отдельный `source_lead_causal_model_v1/state.json`;
- новая схема принимается только при exact
  `station + local_date + reached + target + token`;
- `model_recorded_at`, `model_decision_at` и `atomic_snapshot_at` обязаны быть
  не позже `FAST_OPEN`;
- поздний model card, соседний token и отсутствующая карточка остаются
  fail-closed;
- старая Canary-схема продолжает проверяться прежним строгим путём;
- новая boundary не пересчитывает 23 старых отказа и не создаёт исторический
  PnL.

## Не изменено

Transition V2, FULL/SIMPLIFIED, thresholds, exact-next, sizing, TP, main
owners/positions/PnL не менялись. Live, orders, risk и Telegram выключены.

## Проверка

- focused: `74 passed`;
- full suite: `6228 passed`, `29 skipped`, `180 subtests`;
- Server68 canary: success, input coverage `PROVEN`, causal-model state
  `source_lead_causal_model_state_v1`, runtime identity `278/278 PROVEN`;
- runtime topology: `128/128` canonical entrypoints matched, shared writers 0,
  failed units 0;
- trading mutations: `0`;
- первый новый естественный post-boundary случай ещё требуется.

Backup:
`/opt/weather-hunt/backups/operational-edge-causal-card-schema-v2-20260826T082000Z`.
Git: `35ab6281`.
