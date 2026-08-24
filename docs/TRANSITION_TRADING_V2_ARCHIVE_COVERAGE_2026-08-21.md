# Transition Trading V2 — полный causal archive scan

Дата снимка: 2026-08-21. Источник: read-only локальная копия Server68
`station_max_jump_atomic_v1/captures`.

## Простой итог

Проверены не отдельные выбранные города, а весь доступный снимок: **4043
атомарных пакета, 46 settlement stations, обычно 12–13 station-days**.

- 3671 пакет образует причинно совместимую reached→exact-next строку;
- 188 пакетов отклонены, потому что reached успел измениться до готовности
  atomic book;
- 184 пакета уже имели видимый исходный `NO_EVIDENCE`;
- нечитаемых пакетов — 0;
- полностью готовых строк для обучения P(next) — 0;
- решение: `NOT_READY_FOR_MODEL`.

Последний пункт не означает, что все дополнительные погодные данные отсутствуют
в архиве. После первого scan адаптер доказывал 8 из 29 групп. Затем из тех же
пакетов причинно подключены temperature sequence, momentum, peak timing,
aviation weather, source freshness и forecast features. Model-ready остаётся
нулём из-за действительно отсутствующих исторических contexts и неполного
покрытия новых City Passport, а не из-за молчаливого отказа.

## Задержка reached → atomic book

- sample: 3671;
- min: 8 s;
- median: 13 s;
- p95: 117 s;
- max: 11604 s.

Большая задержка сама по себе не переписывается в «ранний доступный вход».

## Причины исходного NO_EVIDENCE

Один пакет может содержать несколько причин:

- `atomic_weather_does_not_include_trigger_max`: 91;
- `atomic_event_source_incomplete`: 36;
- `exact_station_date_event_missing_or_duplicate`: 21;
- bucket mismatch по четырём ролям: 90 суммарных отметок;
- missing higher roles: 26;
- side mismatch higher roles: 21.

Отдельный заметный случай: **MPMG — 45/45 пакетов отклонены**. Из них 36 имеют
`atomic_event_source_incomplete`, 9 —
`exact_station_date_event_missing_or_duplicate`. Это отдельный технический
хвост источника/события; он не должен чиниться ослаблением V2 causal contract.

## Покрытие

Все 46 станций присутствуют в отчёте. Наибольшее число причинно совместимых
строк: KAUS 174, KBKF 171, KATL 151, KSEA 137, KSFO 133. Это не рейтинг качества
городов и не торговый результат — только объём пригодных reached events.

Базовые identity/source поля доказаны для каждой принятой строки. Дополнительное
реальное покрытие:

- temperature sequence: 3567/3671;
- heating velocity и time-since-last-high: 3542/3671;
- heating acceleration: 3527/3671;
- time-to-peak и peak phase: 3441/3671;
- forecast age/range/Tmax/error/disagreement: 3405/3671;
- cloud: 3627/3671; precipitation: 3668/3671; wind: 3651/3671;
- source freshness: 3671/3671;
- City Passport: 527/3671;
- historical reversal context: 508 PROVEN, 18 NO_EVIDENCE, остальные missing.

Historical plateau и reheat contexts отсутствуют во всех 3671 строках. Их нельзя
заменять эвристикой или поздним знанием. Поэтому baseline P(next) ещё не объявлен
готовым по полному ТЗ.

## Воспроизведение

Скрипт:
`work/build_transition_feature_coverage_v2.py`.

Он создаёт компактные JSON/Markdown reports, не создаёт proposal, owner,
position или order и имеет `decision_influence=false`.

## Следующий безопасный шаг

Найти канонический исторический источник plateau/reheat и связать его только как
предрешенческий frozen context. Отдельно решить sparse coverage City Passport.
После этого определить честный минимальный baseline feature schema; не считать
отсутствующий context нулём и не придумывать threshold.
