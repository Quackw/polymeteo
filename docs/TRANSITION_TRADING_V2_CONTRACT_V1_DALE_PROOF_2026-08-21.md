# Transition Trading V2 contract v1 — Dale Proof

Дата: 2026-08-21. Scope: локальный disabled-by-default контракт, без runtime
deployment и без economic activation.

## Простой итог

Создана отдельная cohort identity `TRANSITION_TRADING_V2`. Ранняя прогнозная
линия в этой новой cohort не может создавать entry, owner или position. Сам V2
также пока не может открыть position: `economic_enabled=false`, activation
timestamp отсутствует.

Legacy positions/PnL не менялись. Live, реальные orders, production risk и
влияние Telegram остаются выключенными.

## PROVEN

- контракт проверяет отдельную cohort identity;
- `EARLY_FORECAST_VALUE` возвращает только `OBSERVATION_ONLY`;
- V2 до activation возвращает только `OBSERVATION_ONLY`;
- unsafe mutations safety/legacy/early/activation отклоняются fail-closed;
- контракт не содержит придуманных probability, freshness, price или value
  thresholds;
- V2 не забирает чужую/legacy cohort;
- 15 targeted tests прошли;
- `py_compile`, `git diff --check` и docs governance прошли.

## PARTIAL

- существующие source/reached/exact-next/owner контуры определены для
  переиспользования, но ещё не соединены V2 adapters;
- targeted baseline соседних компонентов имеет 150 passed и 8 известных
  отказов из-за отсутствующего legacy runtime config fixture
  `config/weather_reprice_selector_v2.json`.

## NO_EVIDENCE

- causal transition dataset;
- calibrated `P(next)`;
- V2 execution/value decision;
- V2 entry, replacement, TP или official close;
- влияние V2 на прибыль.

## CONTRADICTED

Отсутствует. Заявлений о готовой экономической стратегии или прибыльности не
делалось.

## Activation и rollback

- Activation: отсутствует, `LOCAL_CONTRACT_ONLY`.
- Server/runtime: не менялся.
- Rollback: удалить только
  `core/transition_trading_v2_contract.py`,
  `config/transition_trading_v2.json`,
  `tests/test_transition_trading_v2_contract.py` и этот proof-документ.
- Полный предремонтный snapshot описан в
  `docs/TRANSITION_TRADING_V2_STAGE0_BASELINE_2026-08-21.md`.

## Следующий gate

Построить causal reached→next dataset только из известных на момент решения
features. Wellington 2026-08-21 обязан доказать запрет hindsight; Busan
2026-08-21 обязан сохранить reached33 и exact-next34 независимо от отставшего
forecast. До versioned/calibrated `P(next)` economic activation запрещена.

