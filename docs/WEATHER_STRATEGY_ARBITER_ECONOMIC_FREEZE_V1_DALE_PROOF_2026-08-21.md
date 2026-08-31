# Weather Strategy Arbiter economic freeze v1 — Dale Proof

Дата: 2026-08-21.

## Что имели

`weather_strategy_arbiter` мог создавать новые самостоятельные
`SHADOW_PAPER_ONLY` позиции. В Стамбуле это дало NO 26°C + YES 27°C при уже
существующем YES 26°C другого paper-контура. Две overlapping strategies
создали противоположную экономику одного `LTFM|2026-08-21`.

## Что изменено

- Любой новый кандидат арбитражной лаборатории, который раньше просил
  `SHADOW_PAPER_ONLY`, теперь сохраняется как `SHADOW_OBSERVATION_ONLY`.
- Сохраняются mode, target, weather evidence, causal book и рассчитанная
  гипотетическая экономика.
- Явно записываются:
  `paper_position_created=false`, `canonical_owner=false`,
  `decision_influence=false` и reason
  `weather_strategy_arbiter_new_economic_entries_disabled_single_owner_v1`.
- Ранее существующие `SHADOW_PAPER_ONLY` позиции не переписаны и продолжают
  сопровождаться до закрытия.
- Installed и candidate реализации синхронизированы и закреплены runtime
  manifests.

## Что намеренно не менялось

Weather formula, remaining heat, exact-next, bucket selection, sizing, TP,
replacement, Transition V2, действующая cohort и PnL accounting не менялись.
Live orders, risk и Telegram не включались.

## Тесты

- Focused + runtime closure + control registry: `11 passed`.
- Full suite: `5917 passed, 29 skipped, 180 subtests passed`; три известные
  order-dependent station-card проверки упали в общем процессе и затем прошли
  отдельно: `11 passed, 49 subtests passed`.
- `git diff --check`: clean в изменённом scope.

## Два canary

1. Изолированный Server68 canary без seed:
   `signals=1`, `observation_only_signals=1`, `active_signals=0`,
   `new_economic_entries_enabled=false`.
2. Изолированный Server68 canary с production seed:
   прежние `causal_signals=4`, `active_signals=3`, `paper_tp_closed=1` сохранены;
   новых кандидатов в текущем tail не было.

Первый установленный Server68 cycle в 2026-08-21T14:47:21Z завершился
успешно. В отчёте сохранены три старые active позиции и одна закрытая; новая
экономическая позиция не создана. Отсутствие нового естественного кандидата
делает end-to-end forward доказательство статуса observation-only пока
PARTIAL, но isolated positive canary доказал саму ветку.

## Server/runtime health

- Timer: active/enabled.
- Service cycle: success, CPU 3.911s, memory peak 130.1M.
- RAM available: 2769 MB.
- Swap: 67.2 MB из 2 GB.
- Disk: 83%, свободно 14 GB.

## Activation boundary

- Boundary:
  `server68-weather-strategy-arbiter-economic-freeze-v1-20260821T144721Z`.
- Backup:
  `/opt/weather-hunt/backups/weather-strategy-arbiter-economic-freeze-v1-20260821T1447Z`.
- Installed SHA:
  - `work/build_weather_strategy_arbiter.py`:
    `a3b084e3b2a13c53b1fb340d360e1fab83122b2af602a757617d91214aa8fecd`;
  - `work/build_weather_strategy_arbiter_candidate.py`:
    `1d5b1a73d65d03ead2f31fd8e0cd8b1ec71ed6290ea98bab33263f49ca386ccb`.

## Rollback

Вернуть два файла из backup в `/opt/weather-hunt/new-chat/work/`. Старый
report/state не удалять. Следующий timer cycle продолжит сопровождать
существующие позиции старой реализацией.

## Dale Proof

### PROVEN

- Новая ветка не создаёт paper position и сохраняет diagnostic receipt.
- Существующая позиция остаётся closeout-only.
- Установленные SHA совпадают с локальными файлами.
- Первый installed cycle успешен, timer active/enabled.

### PARTIAL

- Первый новый естественный кандидат после boundary ещё не появился.

### NO_EVIDENCE / UNPROVEN

- Влияние на будущую доходность: ремонт разделяет учёт, но сам не является
  торговой моделью.

### CONTRADICTED

- Нет.

## Значение

Количество новых paper-входов именно из старого arbiter становится нулевым.
Его наблюдения и альтернативная статистика сохраняются. Канонический выбор
корзины, исполнение и TP других контуров не меняются. Это предотвращает новое
смешивание противоположных позиций и делает доказательство прибыли честнее.

