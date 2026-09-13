# Амстердам, 9 сентября: проигрыш NO 18°C после охлаждения на 5°C

## Что проверяем

Утверждение: учебный NO18 был разумным поздним входом по новой информации. **ОПРОВЕРГНУТО.** EHAM достиг 18°C в 13:55 местного времени; в 21:36 при входе было уже 13°C. Несмотря на это, некалиброванное распределение дало NO18 74,387%, а кошелёк купил одностороннюю цену 0,001 без пути выхода.

## Доказательства и развитие событий

- Расчётная станция EHAM и официальный NOAA WRH совпадают; финальный максимум и победитель рынка — 18°C.
- Пик 18°C зафиксирован в 13:55 CEST. Наблюдение 13°C в 21:25 получено Polymeteo в 21:27:24.
- Сигнал 21:32:46, вход 21:36:47. Цена NO18 0,001, bid отсутствовал; 1000 контрактов стоили $1 + $0,04995 сценарной комиссии.
- Модель дала NO18 0,74387209. Сохранённый после входа полный снимок с той же вероятностью имел среднее максимума 18,645°C, σ 0,934°C и `calibration_validated=false`.
- Семь последующих сохранённых снимков этой NO-корзины не показали ни одного bid. NO получил нулевое погашение; учебный убыток $1,04995. Реальных заявок не было.

Путь данных: AviationWeather/NOAA EHAM → контракт погодного источника → атомарный паспорт → исследовательское распределение финальной корзины → `current_no_paper_v1` → учебный кошелёк → точное погашение токена.

## Альтернативные объяснения

1. **Главное:** общедневная ошибка прогноза была превращена в финальное распределение без местной фазы суток и факта охлаждения на 5°C после пика.
2. **Главное:** отдельный кошелёк допустил некалиброванный current-NO, который основной операторский портфель специально блокирует.
3. **Усилило:** правило входа проверило только ask и минимум $1, но не двусторонность стакана и возможность закрыть 1000 контрактов.
4. Случайная ошибка вероятности возможна в отдельном событии, но не объясняет нарушение заранее существующих защитных правил.

## Три преимущества и сверка контуров

- Погодное преимущество: **нет**.
- Преимущество во времени: **нет** — вход почти через 8 часов после пика.
- Преимущество исполнения: **нет** — обратная ликвидность не доказана и в проверенных снимках отсутствует.
- Основной учебный портфель ранее торговал YES17, другой корзиной, и закрыл её по take-profit с +$0,40731. Это не точная противоположная позиция NO18, но отдельные владельцы по одной станции и дню нельзя складывать как одну стратегию.

## Связь с прошлыми случаями и прежним ремонтом

Как и в Хельсинки и Стамбуле этого дня, current-NO вошёл поздно по 0,001, использовал некалиброванную вероятность и не имел bid. Повторяемость механизма: 3 из 3 закрытых позиций этого нового кошелька. Это доказывает общий дефект отбора внутри данной группы, но не долгосрочную частоту всех NO-идей. Ремонт `NEXT_REACHED → FINAL_BUCKET` здесь формально применён; проверка его достаточности **ослаблена**, потому что финальность по времени не добавлена.

## Следующий честный тест

На будущих днях сравнить текущую формулу с вариантом, который знает местное время, достигнутый максимум, дистанцию охлаждения, оставшееся окно прогрева и наличие полного выхода. Нельзя повышать или подбирать порог на этих трёх исходах. Успех — такие поздние NO отбрасываются, а заранее зарегистрированные верхние NO остаются доступными для проверки.

## Отпечаток обучения и статус

- `case_id`: `amsterdam-2026-09-09-current-no-18-loss`
- `station_icao`: EHAM; `market_date`: 2026-09-09
- `claim_under_test`: late current-NO had causal weather and execution edge
- `weather_story`: reached 18°C → cooled to 13°C → official final 18°C
- `model_path`: uncalibrated FINAL_BUCKET complement produced NO18=0.74387209
- `weather_regime`: strong_post_peak_cooling
- `information_trigger`: late_current_METAR_plus_static_daily_tmax_distribution
- `operational_source_path`: observation 19:25UTC → receipt 19:27:24UTC → book 19:36:06UTC → entry 19:36:47UTC
- `operational_source_confirmation`: CONFIRMED_OFFICIAL
- `reached_vs_finality`: reached maximum known; finality time-conditioning absent
- `failure_layer`: probability, admission, execution
- `failure_mode`: uncalibrated_late_current_no_with_no_exit_book
- `opportunity_status`: captured_bad_entry
- `weather_edge` / `timing_edge` / `execution_edge`: no / no / no
- `evidence_grade`: confirmed
- `repair_hypothesis`: late-day finality gate plus two-sided exit-liquidity gate
- `repair_test_status`: forward_pending
- `producer_coverage`: current NO paper, shadow, atomic passport, main natural paper and official settlement checked; global historical universe unknown
- `economic_conflict`: different-bucket overlapping owner history; no same-token opposite position found
- `missing_evidence`: exchange fill and actual fee receipt; they do not change the paper-policy verdict
- `repair_decision`: repair isolated current-NO admission and execution; no runtime change in this review

Общий доказательный пакет: `outputs/current_no_three_losses_2026-09-10/evidence.json`. Совместимость: COMPATIBLE, SHA `220815e3022fef745a20f0a53c36ceea4901943bfbdf6353c940ecf85ebd5eba`.
