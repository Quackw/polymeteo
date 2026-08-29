# Beijing 2026-08-26 — FAST 27°C, exact YES28 and causal-card gap

## Проверяемое утверждение

> Polymeteo имел причинно доказанный и исполнимый вход в YES28 до переоценки
> рынка 26 августа.

**Вердикт: НЕ ДОКАЗАНО.** Раннее получение температуры и exact-token стакан
доказаны, но причинная модельная карточка и разрешённый paper-entry отсутствуют.
Исторический PnL не восстанавливается.

## Что показывает скриншот

- рынок: `highest-temperature-in-beijing-on-august-26-2026`;
- отображаемый лидер: `28°C — 99.9%`;
- видимые `20°C or below`, `21°C`, `22°C` — ниже 1%;
- график показывает ступенчатую позднюю переоценку к 28°C, но не содержит
  точных времён курсора, стакана или исполнения;
- SHA256 скриншота:
  `e39088c16a4d4f23caeaee3198a1aae14a939c638fd90c5cea10ff7daea2ea81`.

## Source contract

- station: `ZBAA`, Beijing Capital;
- local date: `2026-08-26`, `Asia/Shanghai`;
- event-specific rules: `NOAA_WRH`, timeseries `Temp`, whole °C;
- event contract identity: `MATCH`;
- contract hash:
  `f59da9cbc8b977e1ac26e93e2efccc2509d3d841566e6e158f9e64ec99ccea5`;
- официальный closeout ещё не завершён;
- legacy passport/closeout metadata всё ещё содержит WU и поэтому имеет
  отчётный drift `WU != NOAA_WRH`. Он не даёт права считать settlement
  доказанным.

## Причинная временная цепочка

Времена ниже — UTC; для Пекина нужно прибавить 8 часов.

| Событие | observed | first seen / cutoff | Вывод |
|---|---:|---:|---|
| FAST WU достиг 27°C | 03:40:43 | 03:40:52 | система узнала почти сразу |
| exact atomic YES28 | — | 03:41:06 | bid 33¢ / ask 49¢ |
| NOAA/METAR 27°C | 03:30:00 | 03:56:04 | FAST был доступен системе на 15м12с раньше |
| FAST WU достиг 28°C | 04:10:42 | 04:11:58 | новый максимум сохранён как повторное обновление дня |
| NOAA/METAR 28°C | 04:00:00 | 04:36:00 | FAST был доступен системе примерно на 24м02с раньше |

Это **lead по времени доставки системе**, а не по физическому времени
измерения: NOAA observation timestamp для 28°C раньше WU timestamp, но строгий
контур получил/закрыл его существенно позже.

## Exact YES28 book

Atomic generation `157d76eb-aad1-4068-920b-e2543f507b33` сохранил в
`03:41:06.902055Z`:

- exact token:
  `110430338939981974800086068622128377673978730282489494225131351203909589531021`;
- bid / ask: `0.33 / 0.49`;
- ask depth: `$3973.0022`;
- order minimum: `5 shares`;
- book hash: `80e1ff2176d68a58abd557025569f2db1a4d3bb9`.

Пять shares по top ask стоили бы минимум `$2.45` без комиссии, поэтому глубины
для минимального paper-размера было достаточно. Но atomic-модель в том пакете
ещё использовала authoritative reached `26°C`, имела `P(YES28)=0.18486574` и
`source_missing=[weather_freshness]`. Нельзя задним числом заменить её
моделью, условленной на FAST 27°C.

К `04:11:15Z` exact YES28 уже стоил `0.57 / 0.63`; book hash
`9423532813d28235d52ed214e6ee3cb0220fd266`. Это показывает движение цены,
но не доказывает исполнимую прибыль без причинной карточки входа и выхода.

## Что прошло и что не прошло

### ДОКАЗАНО

- WU раньше строгого контура доставил системе новые 27°C и 28°C;
- для перехода `27 → 28` был неизменяемо сохранён exact-token YES28 book;
- fallback на поздний или соседний token не использован;
- реальных заявок и торговых mutations: `0`.

### ЧАСТИЧНО ДОКАЗАНО

- рынок позднее выбрал 28°C с 99.9%; официальный settlement ещё ожидается;
- ценовое движение `ask49¢ → ask63¢` видно в причинных atomic archives, но
  точка выхода и TP отсутствуют.

### НЕ ДОКАЗАНО

- FULL/SIMPLIFIED оценка, причинно условленная на FAST reached27;
- разрешённый edge и paper-entry YES28;
- realized TP, open mark или official PnL этой гипотетической позиции;
- точное соответствие ступеней графика времени FAST/NOAA без cursor data.

## Найденный системный разрыв

`source_divergence_shadow_v1` правильно считал station-day одной независимой
единицей, но последующие ступени 25/26/27/28 сохранил только как
`REPEATED_FAST_UPDATE_SAME_INDEPENDENT_CASE`. Для них не создавались отдельные
transition artifacts. Параллельно `source_lead_causal_model_v1` многократно
возвращал `CAUSAL_ATOMIC_MODEL_SNAPSHOT_UNPROVEN`, поэтому карточка ZBAA не
появилась даже после нескольких новых generations.

Статистический dedup station-day нужно сохранить, но он не должен уничтожать
причинные артефакты каждого нового перехода `X → X+1`.

## Узкий последующий ремонт

1. Сохранять отдельный immutable transition receipt/card для каждой новой
   FAST-ступени внутри дня, продолжая считать весь station-day одной
   независимой статистической единицей.
2. Читать source-authority snapshot и atomic passport как одну generation-пару;
   при race делать idempotent retry, не брать поздний snapshot.
3. Протянуть event-specific `NOAA_WRH` identity в официальный closeout/health,
   не оставляя legacy WU владельцем settlement.
4. Не менять модель, пороги, exact-next, sizing, TP или owner policy.

## Forward-проверка

После новой activation boundary на 2–5 независимых station-day требовать:

`FAST X → transition receipt → same-generation model card → exact YES(X+1)`
`book → paper decision`,

с точными token, generation, book hash и без исторического backfill.
