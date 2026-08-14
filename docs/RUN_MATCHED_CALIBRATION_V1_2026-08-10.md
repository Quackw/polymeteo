# Run-matched station calibration v1

## Почему понадобился ремонт

Старая station calibration была причинной, но обучалась только на последнем
полном прогнозе, известном до местной полуночи станции. Runtime при этом часто
использует более позднюю комбинацию IFS/AIFS, в том числе partial-day AIFS.
Применять старую среднюю ошибку к такому прогнозу нельзя: меняется горизонт и
набор оставшихся часов. Formula v2 поэтому правильно уходила в fallback, но
точная вероятность градуса оставалась без station calibration.

## Новый контракт

`market_interval_exact_run_calibrated_normal_v3` применяет bias/std только если
совпали все поля:

- станция и market local date;
- набор decision-моделей;
- offset каждого model cycle от местной полуночи станции;
- `coverage_status` (`full_day` или `partial_day`);
- первый и последний покрытый local hour;
- минимум восемь исходов, официально доступных до начала целевого station-day;
- SHA-256 station CSV, закреплённый в manifest.

Любое отсутствие или несовпадение оставляет формулу в видимом fallback с
нулевым calibration sample size. Это не разрешение ослаблять weather, book,
fee, depth, timing или causal source gates.

## Источник данных

Builder `scripts/build_station_model_run_matched_calibration_v1.py` не вызывает
сеть. Он реконструирует реально сосуществовавшие пары из append-only IFS/AIFS
history и соединяет их с замороженной официальной истиной из
`config/station_model_calibration_v2`. Прогноз, появившийся после окончания
station-day, в обучение не попадает.

Получено 24,432 run-signature rows для 48 станций. Для текущих 46 городов
10 августа найдено точное историческое соответствие: 23–24 station-days на
каждую текущую signature.

## Forward-like историческая проверка

Каждая оценка использовала только более ранние официально доступные исходы.
На 684 observations, соответствующих текущим 46 signatures:

| Метрика | fallback v2 | exact run-matched v1 |
|---|---:|---:|
| MAE Tmax | 1.573°C | 0.963°C |
| RMSE Tmax | 1.981°C | 1.275°C |
| Попадание в целый градус | 16.96% | 33.33% |
| Mean probability истинного градуса | 16.12% | 25.74% |
| Mean negative log score | 2.190 | 1.680 |

Это доказывает улучшение weather probability layer на замороженной истории,
но не доказывает прибыль. Прибыль требует новых forward paper entries с
реальными ask/bid/depth/fees и официальным settlement. Formula v3 начинает
отдельную версию вероятностного контура; frozen v12 не смешивается с ней.

## Safety

- paper/shadow only;
- live orders, risk limits и Telegram не меняются;
- старые calibration artifacts не удаляются;
- source mismatch и artifact hash mismatch fail closed;
- все исходные наблюдения и старые формулы сохраняются для сравнения.
