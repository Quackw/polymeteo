# City DNA Audit v1

Снимок: `2026-08-18T20:24:40+00:00`. Только research/paper; влияние на решения отключено.

## Главный вывод

Карта отделяет город с повторяемым исполнимым движением от города, где виден только красивый график. Сырой PnL старых пересекающихся позиций не используется для продвижения.

## С чего начинать

- Лучший доступный captured-control: Стамбул (`LTFM`) — один причинно исполнимый паттерн уже взят, но есть также один пропуск и lifecycle gap; это контроль повторяемости, а не доказательство прибыли.
- Главная потеря на конверсии: Панама (`MPMG`) — есть исполнимое движение, но lifecycle не превращает его в завершённую paper-позицию.
- Шумовой контроль: Гуанчжоу / Baiyun (`ZGGG`) — нужен, чтобы не принять красивую волатильность за edge.
- Первый эксперимент должен быть общим для этих трёх ролей и forward-only: один и тот же causal snapshot/execution contract, разные городские признаки только как наблюдаемые поля.

## Приоритетные города

| ICAO | Город | Класс | Доказательство | PSF | Исполнимо взяли / пропустили | Lifecycle gaps | Шум | Источник |
|---|---|---|---|---:|---:|---:|---:|---:|
| EFHK | Хельсинки | PROBLEM | PROVEN | 5 | 0 / 1 | 2 | 4 | 0 |
| LTFM | Стамбул | EDGE | PROVEN | 5 | 1 / 1 | 1 | 2 | 1 |
| NZWN | Веллингтон | PROBLEM | PROVEN | 4 | 1 / 0 | 2 | 1 | 0 |
| EGLC | Лондон | PROBLEM | PROVEN | 3 | 0 / 1 | 3 | 3 | 1 |
| EHAM | Амстердам | PROBLEM | PROVEN | 3 | 0 / 0 | 2 | 1 | 1 |
| HKO | Гонконг | PROBLEM | PROVEN | 3 | 0 / 1 | 3 | 1 | 3 |
| KLGA | Нью-Йорк | PROBLEM | PROVEN | 3 | 0 / 0 | 2 | 3 | 1 |
| MPMG | Панама | PROBLEM_EDGE_NOT_CONVERTED | PROVEN | 3 | 0 / 2 | 2 | 0 | 2 |
| RKPK | Пусан | PROBLEM | PROVEN | 3 | 0 / 0 | 2 | 1 | 0 |
| RKSI | Сеул (Инчхон) | PROBLEM | PROVEN | 3 | 0 / 0 | 2 | 1 | 0 |
| SBGR | Сан-Паулу | PROBLEM | PROVEN | 3 | 0 / 0 | 2 | 2 | 2 |
| EDDM | Мюнхен | PROBLEM | PROVEN | 2 | 0 / 0 | 2 | 2 | 1 |

## Все города

| ICAO | Город | Класс | Traits | Evidence | PSF dates | Learning-ready |
|---|---|---|---|---|---:|---:|
| EFHK | Хельсинки | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PROVEN | 5 | 11 |
| LTFM | Стамбул | EDGE | EDGE_CANDIDATE, NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PROVEN | 5 | 17 |
| ZGGG | Гуанчжоу / Baiyun | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 5 | 10 |
| NZWN | Веллингтон | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE | PROVEN | 4 | 5 |
| RJTT | Токио | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 4 | 13 |
| ZGSZ | Шэньчжэнь | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 4 | 15 |
| EGLC | Лондон | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PROVEN | 3 | 14 |
| EHAM | Амстердам | PROBLEM | LIFECYCLE_PROBLEM, BASE_EVIDENCE | PROVEN | 3 | 13 |
| EPWA | Варшава | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 3 | 24 |
| HKO | Гонконг | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, SOURCE_FRAGILE | PROVEN | 3 | 1 |
| KLGA | Нью-Йорк | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PROVEN | 3 | 23 |
| MPMG | Панама | PROBLEM_EDGE_NOT_CONVERTED | EDGE_CANDIDATE, LIFECYCLE_PROBLEM, SOURCE_FRAGILE | PROVEN | 3 | 0 |
| OEJN | Джидда | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 3 | 14 |
| RKPK | Пусан | PROBLEM | LIFECYCLE_PROBLEM, BASE_EVIDENCE | PROVEN | 3 | 10 |
| RKSI | Сеул (Инчхон) | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PROVEN | 3 | 14 |
| RPLL | Манила | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 3 | 8 |
| SBGR | Сан-Паулу | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, SOURCE_FRAGILE, BASE_EVIDENCE | PROVEN | 3 | 14 |
| UUWW | Москва | BASE | BASE_EVIDENCE | PARTIAL | 3 | 16 |
| ZSQD | Циндао | BASE | BASE_EVIDENCE | PARTIAL | 3 | 11 |
| ZUUU | Чэнду | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 3 | 8 |
| — | Все отслеживаемые города соответствующей unit cohort | BASE | — | PARTIAL | 1 | 0 |
| CYYZ | Торонто | BASE | BASE_EVIDENCE | PARTIAL | 2 | 27 |
| EDDM | Мюнхен | PROBLEM | LIFECYCLE_PROBLEM, NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PROVEN | 2 | 13 |
| FACT | Кейптаун | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 10 |
| KSFO | Сан-Франциско | BASE | BASE_EVIDENCE | PARTIAL | 2 | 28 |
| LEMD | Мадрид | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 16 |
| LIMC | Милан | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 15 |
| LLBG | Тель-Авив | BASE | BASE_EVIDENCE | PARTIAL | 2 | 18 |
| LTAC | Анкара | BASE | BASE_EVIDENCE | PARTIAL | 2 | 14 |
| SAEZ | Буэнос-Айрес | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 17 |
| VILK | Лакхнау | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 12 |
| WSSS | Сингапур | BASE | BASE_EVIDENCE | PARTIAL | 2 | 11 |
| ZBAA | Пекин | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 18 |
| ZHHH | Ухань | BASE | BASE_EVIDENCE | PARTIAL | 2 | 8 |
| ZSPD | Шанхай | BASE | BASE_EVIDENCE | PARTIAL | 2 | 16 |
| ZUCK | Чунцин | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 2 | 8 |
| — | Все 51 рынка максимальной температуры; forensic subset 23 closing-like | NO_EVIDENCE | — | PARTIAL | 1 | 0 |
| — | Зрелая азиатская группа — 14 дополнительных рынков | NO_EVIDENCE | — | PARTIAL | 1 | 0 |
| KATL | Атланта | BASE | BASE_EVIDENCE | PARTIAL | 1 | 61 |
| KBKF | Денвер | BASE | BASE_EVIDENCE | PARTIAL | 1 | 21 |
| KLAX | Лос-Анджелес | BASE | BASE_EVIDENCE | PARTIAL | 1 | 22 |
| KMIA | Майами | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 1 | 21 |
| KORD | Чикаго | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 1 | 21 |
| LFPB | Париж | NOISY | NOISY_REVERSAL_PRONE, BASE_EVIDENCE | PARTIAL | 1 | 12 |
| MMMX | Мехико | BASE | BASE_EVIDENCE | PARTIAL | 1 | 10 |
| OPKC | Карачи | NO_EVIDENCE | — | PARTIAL | 1 | 6 |
| RCSS | Тайбэй (Songshan) | BASE | BASE_EVIDENCE | PARTIAL | 1 | 14 |
| RCTP | Тайбэй | NO_EVIDENCE | — | PARTIAL | 1 | 0 |
| WMKK | Куала-Лумпур | BASE | BASE_EVIDENCE | PARTIAL | 1 | 12 |
| KAUS | Austin / Bergstrom | BASE | BASE_EVIDENCE | NO_EVIDENCE | 0 | 28 |
| KDAL | Dallas / Love Field | BASE | BASE_EVIDENCE | PARTIAL | 0 | 21 |
| KHOU | Houston / Hobby | BASE | BASE_EVIDENCE | PARTIAL | 0 | 32 |
| KSEA | Seattle / Sea-Tac | BASE | BASE_EVIDENCE | PARTIAL | 0 | 28 |

## Ограничения

- `PROVEN` относится к повторяемости документированного паттерна, а не к доказанной прибыли.
- Official settlement, realized paper TP и open mark не складываются.
- WeatherBuck и flip-learning могут содержать пересекающиеся station/date/token; их сырой PnL только диагностический.
- Рыночный movement-profile в этом снимке покрывает один архивный день; многодневный характер пока в основном подтверждается PSF-кейсами и потому подвержен screenshot-selection bias.
- Любое модельное правило после этой карты получает отдельную activation boundary и forward-only когорту.
