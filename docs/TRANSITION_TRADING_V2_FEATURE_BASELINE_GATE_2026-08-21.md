# Transition Trading V2 — feature baseline gate (2026-08-21)

## Простой итог

В причинный исследовательский baseline добавлены уже сохранённые на момент
решения признаки погоды и прогрева. Никакой торговый код, выбор корзины,
размер, владелец позиции, TP или PnL не менялись.

На одном и том же будущем отрезке из 867 полностью доказанных переходов модель
с признаками дала:

- Brier: `0.072212` против `0.131159` у причинной истории города;
- log loss: `0.241203` против `0.425507`;
- правильное направление при пороге 0.5: `90.31%` против `83.97%`.

Это сильный исследовательский сигнал, но не доказательство прибыли и не
разрешение использовать вероятность во входах.

## Что использовано

- прогноз минус уже достигнутый максимум;
- разногласие прогнозных моделей;
- скорость и ускорение прогрева;
- время после предыдущего максимума и число повторов максимума;
- причинная оценка времени до типичного пика;
- ветер, облака и погодные явления;
- только ранее известная история plateau/reheat/reversal;
- явный признак единицы рынка C/F.

Цена рынка, итоговый максимум, будущий стакан, PnL и официальный результат в
признаки не входят.

## Покрытие и исключения

- train: `2141` строк в split, `1972` полных строк использовано;
- validation: `893` строк, `867` полных строк использовано;
- `195` строк суммарно исключены из-за отсутствующего обязательного признака;
- отсутствующие значения не заменялись нулями, средними или defaults;
- нарушений causal clock: `0`;
- train и validation разделены по датам, а train-label обязан быть известен до
  первого validation decision.

## Dale Proof

### PROVEN

- Оценщик детерминирован и не требует внешней ML-библиотеки.
- Все признаки взяты из замороженного causal snapshot либо из истории,
  известной до текущего решения.
- Проверка отклоняет признак, известный после decision, и историю, ставшую
  известной не раньше decision.
- Сравнение выполнено на одинаковых 867 validation-строках.
- Признаки заметно улучшили Brier, log loss и accuracy относительно трёх
  простых ориентиров.
- `paper_only=true`, `shadow_only=true`, `decision_influence=false`.

### PARTIAL

- Validation охватывает только последние три рыночные даты архива
  (`2026-08-18`—`2026-08-20`).
- Строки являются отдельными reached→next переходами; несколько переходов
  одного station-day не являются независимыми днями.
- Калибровка выглядит разумно, но ещё не подтверждена на новых forward-днях.

### NO_EVIDENCE / UNPROVEN

- Не доказана прибыль после исполнимых bid/depth, fees и slippage.
- Не доказано, что порог 0.5 или любой другой порог пригоден для входа.
- Не доказано право baseline менять exact-next, owner, sizing или TP.

### CONTRADICTED

- Нет.

## Gate и продолжение основного ТЗ

Основное ТЗ можно продолжать сразу после этого этапа: технический baseline
собран, causal clock чист, и действующий paper-контур не затронут.

Следующий раздел ТЗ должен оставаться shadow-only: walk-forward по новым датам,
оценка по независимым station-day и проверка калибровки. Экономическую
активацию P(next) нельзя делать до отдельной forward boundary и отдельного
доказательства исполнения и прибыли.

## Воспроизведение

```bash
/Users/mac/miniforge3/bin/python3 -B -m pytest -q \
  tests/test_evaluate_transition_pnext_feature_baseline_v2.py \
  tests/test_evaluate_transition_pnext_baseline_v2.py \
  tests/test_transition_dataset_adapters_v2.py \
  tests/test_transition_dataset_v2.py \
  tests/test_transition_historical_context_v2.py \
  tests/test_transition_outcome_labels_v2.py

python3 -B work/evaluate_transition_pnext_feature_baseline_v2.py \
  --labelled /private/tmp/transition-v2-labelled-v2.jsonl \
  --contexts /private/tmp/transition-v2-historical-context-v2.jsonl \
  --split /private/tmp/transition-v2-temporal-split-v2.json \
  --report /private/tmp/transition-v2-pnext-feature-baseline-report.json
```

Результат тестов: `28 passed`.

