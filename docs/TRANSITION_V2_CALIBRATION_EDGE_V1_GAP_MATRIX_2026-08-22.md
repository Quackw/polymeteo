# Transition V2 Probability Calibration & Market Edge V1 — исходная карта

Дата исходной точки: 2026-08-22. Ветка: `codex/missed-ledger-projection-v1`.
HEAD: `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`.

## Простой итог

Вероятностная основа уже существует, но новый слой нельзя считать готовым.
FULL и SIMPLIFIED дают две сопоставимые теневые вероятности. Исторический
walk-forward и Brier уже есть. Однако новое ТЗ требует более строгой единицы
независимости, отдельного frozen calibration manifest, причинных времён запроса
и получения стакана, исполнимого VWAP, доказанной комиссии и двух естественных
canary. Эти требования нельзя закрывать старыми названиями или догадками.

## Что уже есть

| Участок | Состояние | Доказательство |
|---|---|---|
| Причинная reached→exact-next строка | Реализовано | `core/transition_dataset_v2.py`, `core/transition_dataset_adapters_v2.py` |
| FULL + SIMPLIFIED на одном frozen snapshot | Реализовано | `core/transition_shadow_observer_v1.py` |
| Сырые и Platt-вероятности | Реализовано исторически | `core/transition_shadow_probability_v1.py`, registry v1 |
| Date-ordered walk-forward, Brier, accuracy, ECE-like bins | Частично | Старый split не зарегистрирован как новый station-day calibration contract |
| Равный вес station-day | Частично | Есть диагностическая macro-линия; нужна единая headline weighting implementation |
| Causal book request/receive timeline | Не реализовано в текущей квитанции | Нет обязательных `book_requested_at` и `book_received_at` |
| MARKET midpoint | Не реализовано в новом каноническом наборе | Нужен первый valid two-sided causal snapshot |
| Ask-side VWAP и глубина | Начато локально в V1 | `core/transition_calibration_edge_v1.py` |
| Net edge | Заблокировано доказательством комиссии | Текущие 5% — проектный fallback; applicability для точного рынка не доказана |
| Shadow economics | Не начато | Нельзя строить до immutable eligibility и official outcome |
| Natural Canary 1/2 | Не доказаны | Synthetic/replay Canary 2 не считается natural по новому ТЗ |

## Новая граница V1

Новый config фиксирует 6 shares только как одинаковый исследовательский размер,
а не как торговый sizing. Partial fill исключается из executable edge. Первый
пригодный стакан должен происходить из запроса, начатого не раньше decision time.
Неизвестная комиссия не равна нулю: raw edge доступен, net edge остаётся unknown.

## Что намеренно не меняется

- признаки и веса FULL/SIMPLIFIED;
- выбор exact-next корзины;
- owner, replacement, sizing, TP и risk;
- действующая cohort и PnL accounting;
- paper/live trading, orders и Telegram;
- Server68 и Server174 на этой локальной стадии.

## Следующий gate

1. Frozen observation/calibration manifest и новый station-day walk-forward.
2. Фиксированные десять ECE bins и cluster bootstrap по station-day.
3. Reader первого причинного request/retry book sequence.
4. Control-case manifest Istanbul/Milan/Munich/positive control.
5. Targeted и полный suite.
6. Только затем отдельный backup и read-only Server68 deployment.
7. Два новых естественных canary; synthetic/replay сохраняются только как
   `SYNTHETIC_TESTED`.

Текущий разрешённый итог: `WAIT_FOR_EVIDENCE`.
