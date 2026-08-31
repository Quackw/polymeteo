# Аудит settlement exact-temperature корзин — 2026-08-27

## Итог

**Вердикт: `CONTAINED`.**

Дефект `official_max >= target` существовал в одном изолированном контуре —
`Source Lead Shadow V1`. Он не находился в общей функции settlement и не
затронул Transition V2, owners, основной paper lifecycle, WeatherBuck,
Operational Edge FAST/CONTROL или post-peak. Но ошибочное значение успело
попасть в собственные `state.json`, `latest.json` и `daily_latest.md` Source
Lead.

Исправлены две исторические shadow-записи:

```yaml
SOURCE LEAD BEFORE: +307.82898 USD
SOURCE LEAD AFTER:    -2.09602 USD
OVERSTATEMENT:       +309.92500 USD
REALIZED TP BEFORE:     0.00000 USD
REALIZED TP AFTER:      0.00000 USD
MAIN PNL MUTATIONS:     0
TRADING MUTATIONS:      0
```

Старые ошибочные значения не уничтожены: для Мехико и Лондона в signal
добавлена `source_lead_settlement_correction_receipt_v1` с previous/corrected
settlement и `main_pnl_influence=false`.

## Область и метод аудита

Проверены tracked Python-пути `core/`, `work/`, `scripts/` и их тесты. В
репозитории нет отдельного каталога с исполняемыми архивными Python-файлами.
Искались прямые и косвенные аналоги:

- `official_max >= target`, `official_max > target`;
- `reached >= target`;
- сравнения final/truth/result с bucket;
- расчёты payout, official settlement PnL, ROI и win/loss counters;
- использование resolved token payout и winner token identity.

Отдельно проверены текущие Server68 states и несколько закрытых позиций в
token-based контурах. Read-only этап завершён до ремонта; ниже приведены его
результаты и последующая узкая коррекция.

## Карта settlement-контуров

| Файл / слой | Тип рынка | Формула до аудита | Корректная формула | Дефект | Затронутые записи | Влияние на PnL |
|---|---|---|---|---|---:|---|
| `core/source_lead_shadow_v1.py` / Source Lead | exact YES `X+1` | `official_max >= target` | `official_result == exact target` | **да** | 2 settled | собственный shadow PnL завышен на `$309.925` |
| `core/operational_edge_shadow_v1.py` / FAST-CONTROL | exact YES | `abs(official_max-target)<=1e-9` | exact equality | нет | 0 settled; 2 open pairs | нет загрязнения |
| `core/source_divergence_shadow_v1.py` | observation only | settlement/PnL отсутствует | не применимо | нет | 0 | нет |
| `core/transition_natural_paper_bridge_v1.py` | exact token | `winner_token_id == position.token_id` | token identity | нет | текущие 59 positions | основной PnL не затронут |
| `core/transition_owner_blocked_shadow_v1.py` | exact token | `winner_token_id == token_id` | token identity | нет | shadow lifecycle | нет |
| `core/transition_canary2_v1.py` | exact token | winner token identity | token identity | нет | canary | нет |
| `work/build_airport_degree_transition_shadow_v1.py` | exact token | resolved token payout `0/1` | token payout | нет | 35 closed runtime positions | нет |
| `work/account_post_peak_upper_no_v11_forward.py` | YES/NO exact token | resolved token payout | token payout | нет | 10 closed station-days | нет |
| `work/build_weatherbuck.py` / WeatherBuck | exact, range, tails | сначала resolved token payout; weather fallback через `[low, high)` | token payout либо явный интервал | нет | старый closeout-only портфель | нет найденного загрязнения |
| `work/run_flip_paper_shadow.py` | exact token | official settlement по token payout | token payout | нет | paper shadow | нет |
| `work/run_flip_paper_shadow.py` physical confirmation | порог физического достижения | `observed_max >= bucket` | порог корректен для этой диагностической/exit-гипотезы | нет | не settlement | не создаёт exact winner |
| `work/build_three_bucket_ladder.py` | три явных интервала | `low <= truth < high` | явный интервал | нет | ladder shadow | нет |
| `work/build_multi_degree_choice_shadow.py` | exact bucket | `final_max == final_target` | exact equality | нет | shadow | нет |
| `work/build_official_weather_closeouts.py` | C exact, F 2-degree range | C exact equality; F lower bound through `lower..lower+1` | contract-specific | нет | closeout reconciliation | PnL не рассчитывает |
| `core/transition_calibration_economics_v1.py` | exact token outcome | принимает proven `target_won` только для того же token | token identity | нет | calibration shadow | нет |
| `work/pair_settlement.py`, compact executor и missed-opportunity | exact token | resolved token payout | token payout | нет | соответствующие shadows | нет |

Пороговые сравнения `observed_max >= bucket` в Flip Paper не являются
settlement: это отдельный признак физического достижения для внутридневного
сопровождения. Официальное закрытие того же слоя находится в
`apply_official_settlements()` и использует payout конкретного token. Поэтому
эти строки не являются повторением Source Lead bug.

## Обязательные regression-кейсы

### Mexico City, MMMX, `YES20`, final `26°C`

- exact token: `YES20`;
- официальный final: `26°C`;
- реальный winning bucket: exact `YES26`;
- старый Source Lead: `target_hit=true`, `+$295.75017`;
- правильный результат: `target_hit=false`, `-$1.04983`;
- realized TP: отсутствует;
- correction receipt:
  `750b4f17edfed1571b5ec68a6b0da4c45c3acaa68538e314fce90c3cbde7d1a3`.

### London, EGLC, `YES24`, final `26°C`

- exact token: `YES24`;
- официальный final: `26°C`;
- реальный winning bucket: exact `YES26`;
- старый Source Lead: `target_hit=true`, `+$12.07881`;
- правильный результат: `target_hit=false`, `-$1.04619`;
- realized TP: отсутствует;
- correction receipt:
  `725d5de8050df18593c7d27211483183355e19e26a23f8f3facdba747bb640ac`.

Публичное подтверждение winning token:

- `https://gamma-api.polymarket.com/events?slug=highest-temperature-in-mexico-city-on-august-26-2026`;
- `https://gamma-api.polymarket.com/events?slug=highest-temperature-in-london-on-august-26-2026`.

Оба обязательных утверждения доказаны тестами и runtime canary:

```text
YES20 при 26°C = LOSS
YES24 при 26°C = LOSS
YES26 при 26°C = WIN
```

## Масштаб загрязнения

Затронуты только поля Source Lead:

- `signals[*].official_settlement.target_hit`;
- `signals[*].official_settlement.official_hold_result_usd`;
- агрегат `official_settlement_pnl_usd`;
- строка official settlement в `daily_latest.md`.

Не затронуты:

- `realized_paper_pnl_usd` и TP counters: до/после равны нулю;
- основной Transition V2 PnL и paper positions;
- owner state;
- FAST/CONTROL advantage;
- Source Divergence economics — слой не выполняет settlement;
- health activation/proof: health использует safety/freshness/counts Source
  Lead, но не его settlement PnL;
- общие ROI/win-loss counters других стратегий.

Текущий `PAPER_EVIDENCE_HEALTH` после ремонта: `broken_count=0`, общий статус
`NEEDS_EVIDENCE` только из-за ещё не накопленных доказательств. Инварианты
`runtime_code_identity` и `source_lead_shadow_v1` имеют `PROVEN`.

## Ремонт

Добавлен единый contract-aware helper
`core/temperature_market_settlement_v1.py`:

- `EXACT` — только equality;
- `OR_ABOVE` — inclusive lower threshold;
- `OR_BELOW` — inclusive upper threshold;
- `RANGE` — inclusive labelled endpoints;
- неизвестный или неполный контракт fail-closed через `ValueError`.

Source Lead теперь явно вызывает helper с `market_type=EXACT`. Формула модели,
вероятности, фильтры, reached, exact-next, sizing, fee и TP не менялись.

Для исторической shadow-коррекции добавлена идемпотентная audit receipt. Она
сохраняет старый settlement целиком, новый settlement целиком, причину
`EXACT_BUCKET_THRESHOLD_SETTLEMENT_CORRECTED_V1` и нулевое влияние на main PnL.

Узкий backup Server68:

`/opt/weather-hunt/backups/exact_bucket_settlement_v1_20260827/`

## Тесты и runtime-доказательство

Профильные тесты:

```text
33 passed
```

Полный suite:

```text
6326 passed, 29 skipped, 182 subtests passed
```

Git code commit:

`2bc7c02e` — `fix exact temperature settlement semantics`

Runtime hashes Server68:

```text
b9a4c529...ca998a6  core/source_lead_shadow_v1.py
7984a404...fe6a07f  core/temperature_market_settlement_v1.py
972fd847...c8c3d32  config/runtime_canonical_entrypoints_manifest.json
```

`runtime_code_identity/latest.json`: `PROVEN`, все `446/446` entries совпали
с source, installed runtime и frozen manifest.

Canary Source Lead завершился с `Result=success`, timer снова `active`,
`systemctl --failed` пуст. Итог runtime report:

```yaml
official_settled_count: 2
official_settlement_pnl_usd: -2.09602
tp_count: 0
realized_paper_pnl_usd: 0
main_pnl_mutations: 0
trading_mutations: 0
state_integrity: PROVEN
```

Проекция основного paper-state `{owners, positions}` непосредственно до и во
время отдельного Source Lead canary имела одинаковый SHA256:

`36ee5cb14ff1cb7e750978d62ad380da9b99d473a4c67885c8de7f9731db688c`.

Дополнительная системная защита: unit Source Lead работает с
`ProtectSystem=strict`; единственные writable paths — собственные state/report
каталоги Source Lead. Основной Transition state передаётся только как input и
не входит в `ReadWritePaths`.

## Первичные пути

Server68:

- `/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1/state.json`;
- `/opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1/latest.json`;
- `/opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1/daily_latest.md`;
- `/opt/weather-hunt/new-chat/outputs/runtime_code_identity/latest.json`;
- `/opt/weather-hunt/new-chat/outputs/PAPER_EVIDENCE_HEALTH.json`;
- `/opt/weather-hunt/state/server68/outputs/transition_v2_natural_paper_bridge_v1/state.json`.

Код:

- `core/source_lead_shadow_v1.py`;
- `core/temperature_market_settlement_v1.py`;
- `core/operational_edge_shadow_v1.py`;
- `core/transition_natural_paper_bridge_v1.py`;
- `core/transition_owner_blocked_shadow_v1.py`;
- `work/build_weatherbuck.py`;
- `work/account_post_peak_upper_no_v11_forward.py`;
- `work/run_flip_paper_shadow.py`;
- `work/build_official_weather_closeouts.py`.

## Ответ на главный вопрос

Ошибка `+$307.83` не была общей settlement-ошибкой Polymeteo. Это был
**изолированный дефект Source Lead с локальным распространением в его
собственную отчётность**. Аналогичная пороговая логика не найдена в основной
стратегии и других проверенных settlement-контурах. Поэтому итоговая
классификация — `CONTAINED`, а не `WIDER CONTAMINATION`.
