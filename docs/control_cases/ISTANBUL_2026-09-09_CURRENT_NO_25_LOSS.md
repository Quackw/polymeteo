# Стамбул, 9 сентября: проигрыш NO 25°C после уже достигнутых 25°C

## Что проверяем

Утверждение: учебный NO25 в 22:36 местного времени отражал полезное погодное преимущество. **ОПРОВЕРГНУТО.** LTFM достиг итоговых 25°C ещё в 11:50; вечером было 23°C. Контур дал NO25 53,553% и купил его по 0,001 без встречного bid.

## Доказательства и развитие событий

- Станция LTFM, дата и официальный источник NOAA WRH совпадают; официальный максимум и выигравшая корзина — 25°C.
- 25°C наблюдались в 11:50 TRT и были сохранены оперативным контуром в 11:55:29. Вход использовал свежее наблюдение 23°C в 22:20, полученное в 22:25:17.
- Сигнал 22:32:46, вход 22:36:47. Цена NO25 0,001; 1000 контрактов стоили $1 + $0,04995 сценарной комиссии. Bid отсутствовал уже на входе.
- Модель дала NO25 0,53553405. Полный снимок после входа сохранил ту же вероятность, среднее максимума 25,083°C, σ 0,758°C и явный статус некалиброванного исследования.
- В шести последующих снимках до завершения рыночного дня bid не появился. Погашение NO равно нулю; учебный убыток $1,04995. Реальных денег не было.

Путь данных: AviationWeather/NOAA LTFM → контракт погодного источника → атомарный паспорт → исследовательское финальное распределение → `current_no_paper_v1` → учебный кошелёк → точное погашение.

## Альтернативные объяснения

1. **Главное:** вероятность финального максимума не была обусловлена поздним временем и уже завершившимся прогревом; условие по достигнутому минимуму само по себе недостаточно.
2. **Главное:** бумажный кошелёк принял строку, которую её же источник называл `UNCALIBRATED_MODEL_NON_MONETARY_ONLY`.
3. **Усилило:** односторонний стакан разрешил вход без проверяемого выхода; 1000 контрактов появились только из-за внутреннего минимума $1 при цене 0,001.
4. Ошибка источника расчёта опровергнута: станция, целая корзина, официальный максимум и погашение согласованы.

## Три преимущества и сверка контуров

- Погодное преимущество: **нет**.
- Преимущество во времени: **нет** — вход почти через 11 часов после пика.
- Преимущество исполнения: **нет** — обратной глубины не было.
- В основном natural-paper портфеле позиции LTFM за эту дату не найдено. Вывод ограничен проверенными владельцами; глобальное отсутствие других исторических контуров не утверждается.

## Связь с прошлыми случаями и прежним ремонтом

Механизм совпадает с Хельсинки и Амстердамом: 0,001, уже достигнутая корзина, позднее охлаждение, некалиброванная высокая NO-вероятность и отсутствие bid. Повторение — 3/3 закрытых случаев нового кошелька. Семантический тип `FINAL_BUCKET` исправил прежнее смешение с `NEXT_REACHED`, но не добавил оценку окончания прогрева; статус проверки ремонта — **ослаблен**.

## Следующий честный тест

Будущий учебный контур должен отдельно оценивать вероятность дополнительного прогрева после достигнутого максимума и только затем вероятность точной финальной корзины. Для денежного paper-входа требуется полный двусторонний путь размера позиции. Проверять на будущих зарегистрированных случаях вместе с отказами; текущие три исхода нельзя использовать для подбора выгодного порога.

## Отпечаток обучения и статус

- `case_id`: `istanbul-2026-09-09-current-no-25-loss`
- `station_icao`: LTFM; `market_date`: 2026-09-09
- `claim_under_test`: late current-NO had causal weather and execution edge
- `weather_story`: reached 25°C before noon → cooled to 23°C → official final 25°C
- `model_path`: uncalibrated FINAL_BUCKET complement produced NO25=0.53553405
- `weather_regime`: post_peak_cooling
- `information_trigger`: late_current_METAR_plus_static_daily_tmax_distribution
- `operational_source_path`: max observation 08:50UTC → first seen 08:55:29UTC; entry observation 19:20UTC → receipt 19:25:17UTC → book 19:36:06UTC → entry 19:36:47UTC
- `operational_source_confirmation`: CONFIRMED_OFFICIAL
- `reached_vs_finality`: reached maximum known; finality time-conditioning absent
- `failure_layer`: probability, admission, execution
- `failure_mode`: uncalibrated_late_current_no_with_no_exit_book
- `opportunity_status`: captured_bad_entry
- `weather_edge` / `timing_edge` / `execution_edge`: no / no / no
- `evidence_grade`: confirmed
- `repair_hypothesis`: late-day finality gate plus two-sided exit-liquidity gate
- `repair_test_status`: forward_pending
- `producer_coverage`: current NO paper, shadow, atomic passport, official closeout and main natural paper checked; global historical universe unknown
- `economic_conflict`: none found in checked main owner
- `missing_evidence`: exchange fill and actual fee receipt; not outcome-changing for this paper diagnosis
- `repair_decision`: repair isolated current-NO admission and execution; no runtime change in this review

Общий доказательный пакет: `outputs/current_no_three_losses_2026-09-10/evidence.json`. Совместимость: COMPATIBLE, SHA `220815e3022fef745a20f0a53c36ceea4901943bfbdf6353c940ecf85ebd5eba`.
