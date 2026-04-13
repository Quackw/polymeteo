# Weather Decision Roadmap

## 1. Что уже есть

Сейчас проект уже покрывает важные слои:

- факт: METAR / Aviation Weather / WU / PWS
- прогноз: Open-Meteo multi-model + TAF
- физика: ветер, инверсия, BL, осадки, облачность, морской бриз
- confidence: отдельный скоринг доверия
- trading: отдельный слой edge-сигналов
- explain: отдельный слой объяснений для Telegram

Это уже хороший базовый стек для weather-trading workflow.

## 2. Что ещё мешает видеть полную картину

Оставшиеся главные пробелы:

- нет отдельного слоя аномалий относительно климата и сезона
- нет отдельного nowcasting-слоя для конвекции/молний/спутника
- нет нормального station-consensus слоя: ближайшие аэропорты, PWS, MADIS/CWOP
- нет отдельной модели "peak lock / late-day cooling" по всем сценариям
- нет scorecard по каждому фактору перед ставкой

## 3. Целевая картина перед ставкой

Перед решением бот должен собирать 6 блоков:

1. Observation layer
- METAR
- WU / PWS
- ближайшие станции
- тренд температуры за 30/60/90 минут

2. Model layer
- ensemble mean
- model spread
- outliers
- short-range vs medium-range расхождения

3. Physical layer
- инсоляция
- облачность по слоям
- влажность / T-Td
- ветер / адвекция
- морской бриз
- инверсия / BL
- осадки / гроза / видимость

4. Climatology layer
- норма для даты
- аномалия от нормы
- percentile для этой даты
- типичные пики по станции

5. Nowcasting risk layer
- спутник
- lightning
- convective growth
- pressure tendency
- rapid temperature stall / cooling

6. Market layer
- distance to threshold
- confidence
- model spread
- market mispricing
- no-trade zone around fragile boundaries

## 4. Лучший формат итогового decision-screen

На одну ставку бот должен уметь показывать:

- текущая T / WU / ближайшие станции
- прогноз MAX и диапазон
- confidence
- пик уже открыт / пик закрыт
- 3 главных bullish факторов
- 3 главных bearish факторов
- anomaly vs climatology
- convective / sea-breeze / cloud risk
- distance to contract boundary
- edge и no-trade / buy / reduce / wait

## 5. Что добавлять следующим

Приоритет 1:
- anomaly engine
- peak-lock / late-day cooling расширить на все города
- station consensus layer

Приоритет 2:
- satellite/lightning nowcasting layer
- pressure tendency and rapid trend alerts
- factor scorecard per contract

Приоритет 3:
- post-analysis: почему ставка была хорошей или плохой
- factor attribution на следующий день
- автоматическая перекалибровка confidence по городу и сезону

## 5a. Какие внешние источники добавить

Observation / aviation:

- Aviation Weather Center METAR/TAF/Data API
- MADIS / 1-minute ASOS / CWOP для плотных наблюдений
- локальные PWS как вторичный источник, а не как единственный truth

Forecast / ensemble:

- ECMWF open data
- NBM / percentile guidance / probabilistic max temperature
- RAP / short-range diagnostics для nowcasting

Nowcasting / convection:

- GOES GLM lightning
- EUMETSAT lightning / imagery для Европы и Средиземноморья
- SPC mesoanalysis для CAPE / CIN / lapse rates / surface convergence

Anomaly / climatology:

- NCEI climate normals
- ERA5 / ERA5-Land для аномалий по дате, часу и типовым паттернам

## 6. Какая архитектура для этого нужна

Желательная структура:

- `project_observations.py`
- `project_models.py`
- `project_forecast_engine.py`
- `project_peak_analysis.py`
- `project_anomalies.py`
- `project_nowcast.py`
- `project_trading.py`
- `project_explanations.py`

Идея простая:

- каждый слой считает свои признаки
- `unified` только оркестрирует
- trading не должен заново изобретать forecast
- explanation не должна заново изобретать trading

## 7. Что будет критерием зрелого продукта

Система зрелая, когда перед каждой ставкой можно быстро ответить:

- что происходит сейчас?
- что ещё может изменить максимум?
- насколько сценарий хрупкий?
- где рынок явно недооценивает или переоценивает риск?
- почему мы вообще уверены именно в этом исходе?
