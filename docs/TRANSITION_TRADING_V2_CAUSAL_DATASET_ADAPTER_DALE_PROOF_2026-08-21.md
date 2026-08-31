# Transition Trading V2 — causal dataset adapter Dale Proof

Дата проверки: 2026-08-21 (Europe/Kiev).

## Итог

**PARTIAL** для всей линии `reached → P(next)`: причинный контракт набора
данных и адаптер реального атомарного архива доказаны, но модель вероятности,
калибровка и экономическая активация ещё не реализованы.

## Проверенный объём

Цель: локальный worktree `bf2b`, ветка `codex/missed-ledger-projection-v1`,
HEAD до изменений `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`.

### Атомарные утверждения

- **PROVEN:** строка V2 создаётся только из полного
  `station_max_jump_atomic_evidence_bundle_v1` со статусом `PROVEN`, безопасным
  read-only контрактом и совпадающими station/date/generation.
- **PROVEN:** exact-next token не вычисляется из температуры; он берётся только
  из явной роли `higher_step_1_yes` того же поколения. Отсутствующий token и
  несовпадающее поколение дают видимый `REJECTED`.
- **PROVEN:** observed/received/decision clocks сохраняются отдельно; поздняя
  готовность atomic book записывается как `reached_to_atomic_seconds`, а не
  превращается в исторический ранний вход.
- **PROVEN:** адаптер не создаёт proposal, owner, position или order;
  `paper_only=true`, `shadow_only=true`, `decision_influence=false`,
  `eligible_for_profit_proof=false`.
- **PROVEN:** повторный запуск на одном пакете даёт тот же `dataset_row_id` и не
  меняет входной пакет.
- **PROVEN:** если максимум успел вырасти до готовности atomic book, старая
  reached generation получает `REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK` и не
  образует ложную обучающую пару.
- **PARTIAL:** реальная интеграция проверена на трёх неизменённых копиях
  Server68, но не на всех 4038 пакетах архива.
- **UNPROVEN:** достаточность причинных features для обучения P(next), качество
  модели, калибровка, Brier score и прибыль.
- **UNPROVEN:** runtime-потребитель и forward activation; код не установлен и
  не включён на Server68.

## Главный прямой сигнал

Три реальные read-only копии атомарных пакетов дали:

| station/day | reached | настоящий exact-next | atomic lag | результат |
|---|---:|---:|---:|---|
| LTAC 2026-08-18 | 27→28°C | 29°C | 24 s | FROZEN_PENDING_LABEL |
| KLGA 2026-08-20 | 82→83°F, затем 85°F | поздняя корзина нового состояния | 6173 s | REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK |
| SBGR 2026-08-20 | 26→27°C | 28°C | 5752 s | FROZEN_PENDING_LABEL |

Большие задержки KLGA/SBGR сохранены как наблюдаемый недостаток цепочки. KLGA
дополнительно доказал supersession guard: старый reached не соединяется с
поздним состоянием. Ни один поздний пакет не истолкован как доказательство
исполнимого входа в момент reached.

## Поддерживающие проверки

- `31 passed` в расширенном V2/atomic scope:
  `test_transition_dataset_v2.py`,
  `test_transition_dataset_adapters_v2.py`,
  `test_station_max_jump_atomic_v1.py`.
- `py_compile` — чисто.
- `git diff --check` для новых файлов — чисто.
- Расширенный соседний suite имеет 18 уже существующих отказов из-за
  отсутствующего `config/station_max_jump_forward_cohort_v1.json`; это не
  вызвано адаптером V2 и не скрывается.

## Противоречия

Первоначальная более слабая проверка принимала полный KLGA bundle. Прямое
сравнение request reached 83°F с event running max 85°F это опровергло. Код и
регрессионный тест исправлены: теперь пакет видимо отклоняется как superseded.

## Граница покрытия

Не проверены все города/дни, outcome labels, walk-forward обучение, calibration,
execution/value/owner/TP/settlement и серверный runtime V2. Live trading,
реальные orders, risk и Telegram не менялись.

## Следующая решающая проверка

Расширить read-only coverage report с текущих реальных двух причинно совместимых
строк на архив: для каждого обязательного feature показать
`PROVEN / MISSING / FUTURE`, не начинать обучение P(next), пока причинное
покрытие не станет явным.
