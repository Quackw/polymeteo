# Transition Trading V2 — historical context and first P(next) baseline

## Исторический контекст

Создан отдельный causal sidecar, frozen snapshot не изменяется.

- labelled rows: **3591**;
- prior-day daily profiles: **503**;
- строки с доказанным предыдущим контекстом: **3355**;
- строки без предшествующих причинных дней: **236**.

Определения:

- plateau: следующий переход в закрытом дне не состоялся;
- reheat: новый reached event после паузы не менее 120 минут;
- reversal: падение минимум на один native degree и восстановление до прежнего
  максимума в причинно сохранённой последовательности.

Для каждой строки используются только более ранние market dates той же станции,
чей official label был известен строго до decision.

## Temporal split

- train dates: 9–17 августа;
- validation dates: 18–20 августа;
- первый validation decision: `2026-08-17T16:30:53+00:00`;
- train candidates: 2698;
- train eligible: **2141**;
- исключено из train из-за поздней label: **323**;
- исключено из train без prior history: **234**;
- validation eligible: **893**;
- train/validation overlap: **0**;
- обе части покрывают одинаковые **45 станций**.

## Первый диагностический P(next)

Это не production model. Проверены три причинных baseline:

| Baseline | Brier ↓ | Log-loss ↓ | Accuracy 0.5 |
|---|---:|---:|---:|
| Train global constant | 0.133781 | 0.438232 | 84.10% |
| Station beta-smoothed | 0.131321 | 0.427463 | 84.10% |
| Causal rolling history | **0.130695** | **0.425053** | 84.10% |

Train positive rate: 84.82%; validation positive rate: 84.10%. Исторический
контекст даёт небольшое, но реальное улучшение calibration metrics. Accuracy не
меняется, потому что threshold 0.5 почти всегда выбирает доминирующий YES-класс.

## Что доказано

- causal prior-day context полезнее одной глобальной вероятности;
- station-specific история также полезна;
- временная стабильность общей частоты высокая;
- одной истории недостаточно для сильной индивидуальной P(next): следующий
  baseline должен добавлять только уже frozen weather/heating/forecast features.

## Что не доказано

- calibrated production P(next);
- экономическая прибыль;
- право менять entries, bucket, sizing или TP;
- готовность MPMG: у неё ещё нет новых causal forward rows.

## Safety

Все результаты `DIAGNOSTIC_ONLY`, `paper_only=true`, `shadow_only=true`,
`decision_influence=false`. Runtime и cohort не менялись.
