# Буэнос-Айрес 2026-08-13 — ранний YES 10°C и поздние качели

## 1. Что проверяем

**Проверяемое утверждение:** Polymeteo причинно и исполнимо открыл бумажный YES 10°C до поздней переоценки рынка, видимой на скриншоте.

**Вердикт: PROVEN для paper-входа и времени относительно позднего движения.** Официальный победитель и официальный PnL пока **UNPROVEN**: closeout SAEZ ещё не наступил.

Главный пробел доказательств — нет официального settlement и точного курсора времени на графике Polymarket. Скриншот сам по себе не доказывает стакан; исполнение подтверждено независимо сохранённым atomic-book.

## 2. Доказательства

- Скриншот: `codex-clipboard-bae4d2de-573a-4f63-b807-b5ffb6d84df2.png`, SHA-256 `20ad429aba0d783bbd1d4b67335ca8469a426c8fa70fbceab5750f53aa1a5182`.
- На скриншоте: 10°C — 91%, 11°C — 3%, 12°C и 13°C — ниже 1%; перед финалом видны несколько быстрых перестановок веса между 10°C и 11°C.
- Canonical server68 paper-lab: пять входных групп и 25 policy-строк. Политики TP25/TP50/TP90/SPLIT/HOLD — альтернативные выходы, а `PERSISTENT_VALUE_TOP2` и `MODEL_REVISION` используют один и тот же токен, время, книгу и цену. Это **одна физическая возможность**, а не две прибыли.
- Exact evaluation: generation `aa772070...`, book hash `386589...`, station SAEZ, date 2026-08-13, unit C, orders sent = false, paper/shadow only.
- Поздний source-authority: settlement station = market station = SAEZ, authorized max = operational max = 10°C, identity/freshness GREEN, конфликтов станции, даты и единиц нет.
- Official closeout, собранный `2026-08-13T20:52:26Z`: `NO_EVIDENCE`, причина `station_day_registered_closeout_not_due`; official max отсутствует.

Классы доказательств:

- **Observed:** видимый график и финальные отображаемые проценты.
- **Corroborated:** atomic-book, сохранённое paper-решение, fee/depth/min-size, последующие executable bids.
- **Derived:** after-cost paper PnL и сравнение альтернативных exit-policy.
- **Inferred:** поздняя рыночная переоценка связана с подтверждением более холодного максимума.
- **Unknown:** точный триггер каждого рыночного скачка и официальный settlement.

## 3. Что происходило

| Время UTC | Что было известно тогда | Рынок / действие | Класс |
|---|---|---|---|
| До 06:55 | Предыдущий forecast mean около 10.613°C; P(10)=13.78%, P(11)=24.84%, P(12)=27.37% | 10°C ещё не имел подтверждённого value-входа | Corroborated |
| 06:55:43–06:56:33 | Новый mean 9.5735°C; running max 6°C; P(10)=29.54%, P(11)=33.02%, P(12)=17.41%; фаза `BEFORE_EXPECTED_WINDOW`, `COOLING_STARTED` | YES10: bid 17¢, ask 20¢. Paper купил 5 shares за $1 + $0.04 fee. Ask depth $15,410; min order 5 выполнен | Corroborated |
| 09:21:57 и далее | Решение уже было заморожено; будущий исход не использовался | SPLIT впервые закрыл положительную часть. Затем TP25/50/90 получили исполнимые bids | Corroborated |
| 14:30:46 | Поверхность всё ещё держала вес выше достигнутого максимума | Отдельный экспериментальный YES12 куплен по 10¢; позднее mark около −$1.0355 | Corroborated |
| 20:50:36 | Authorized и operational max уже 10°C | Поздний экспериментальный YES11 по avg 5.4545¢; mark ещё не доказан | Corroborated |
| 20:50:55 | Exact SAEZ max 10°C, authority GREEN | YES10 executable bid 95¢; HOLD mark +$3.69812 after costs | Corroborated |
| 20:54:28 | Скриншот получен | 10°C отображается 91%, после серии качелей с 11°C | Observed |
| После скриншота | Station day ещё не закрыт официально | Official result pending | Unknown |

## 4. Альтернативные объяснения

| Объяснение | За | Против | Что различит | Ранг |
|---|---|---|---|---|
| Причинная forecast revision сделала 10°C дешёвой value-корзиной | Mean снизился 10.613→9.5735; P10 вырос 13.78%→29.54%; вход сохранён до движения | Один случай не доказывает устойчивость модели | Независимые official closeouts той же frozen-линии | 1 |
| Это была только рыночная микроструктурная аномалия | 10°C стоил 20¢ при более дорогом 11°C | Ask depth был большим; `$1` и `$10` полностью исполнимы, поэтому это не одиночный тик | Повтор на рынках с сопоставимой глубиной | 2 |
| Финал вызван поздним источником, а ранний вход был случайностью | Поздний exact source действительно пришёл к max10 | Раннее решение уже имело причинный forecast/value edge и не знало будущего max | Official cohort и forecast-revision ablation | 3 |
| Разница 91% на скрине против bid95% — ошибка данных | Значения отличаются | Снимок и canonical book сделаны не одновременно; это нормальная краткая волатильность | Синхронный cursor + book snapshot | 4 |

## 5. Три преимущества

| Преимущество | Есть? | Доказательство | Ограничение |
|---|---|---|---|
| Weather edge | Да, предварительно | Причинная revision подняла P10 до 29.54%; поздний exact SAEZ max = 10°C | Official max pending; один случай не калибрует вероятность |
| Timing edge | Да | Вход 06:55Z, первые положительные exits с 09:21Z, поздний финальный рывок существенно позже | Точного курсора рывка на скрине нет |
| Execution edge | Да для paper | Ask20¢, 5 shares, min-size выполнен, большая ask depth; `$10` симуляция fully filled по avg20.588¢ | Реальный ордер не отправлялся |

## 6. Что взяли и упустили

| Возможность | Вход | Выход / mark | Результат | Статус |
|---|---:|---:|---:|---|
| YES10, TP25 | 20¢ + fee | bid27¢ | +$0.26073 | paper realized |
| YES10, TP50 | 20¢ + fee | bid33¢ | +$0.55473 | paper realized |
| YES10, TP90 | 20¢ + fee | bid45¢ | +$1.14812 | paper realized |
| YES10, HOLD | 20¢ + fee | bid95¢ | +$3.69812 | executable paper mark, не realized |
| YES10, `$10` scale | avg20.588¢ + fee | не симулируем будущий выход | вход полностью исполним, slippage0.588¢ | counterfactual only |
| YES12 | 10¢ + fee | bid0.1¢ | около −$1.0355 | adverse active paper |
| YES11 поздний | avg5.4545¢ + fee | mark pending | pending | слишком поздно для вывода |

Значения TP и HOLD нельзя складывать. Две signal-label для YES10 также нельзя складывать: это один token и один atomic trigger.

## 7. Аудит решений

### Ранний YES10

1. Тогда были известны свежая model revision, exact station/date/unit и исполнимый стакан.
2. Сработали `PERSISTENT_VALUE_TOP2` и `MODEL_REVISION`, но на одном trigger.
3. Процесс был разумным: P10 29.54% против ask20¢ после fee reserve, min-size и depth доказаны.
4. Последующее движение оказалось благоприятным.
5. Процесс можно повторять только как frozen paper cohort до official-калибровки.

### Поздние YES12 и YES11

1. Модель продолжала держать массу на верхних корзинах.
2. Экспериментальные линии открыли соседние степени.
3. Для исследования это допустимо, но для единого портфеля такие экспозиции должны неттироваться и конкурировать с reached10.
4. YES12 сейчас неблагоприятен; YES11 ещё не оценён.
5. Не повторять как независимые прибыли; держать в probation и station-day portfolio accounting.

## 8. Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `buenos-aires-2026-08-13-early-10c-capture`
- `station_icao`: SAEZ
- `weather_regime`: cold forecast revision / low daytime maximum
- `information_trigger`: run/model revision before expected window
- `failure_layer`: none for YES10; signal/portfolio overlap for YES11/12
- `failure_mode`: adjacent upper-bucket overlap after correct central capture
- `opportunity_status`: captured
- `weather_edge`: yes, preliminary
- `timing_edge`: yes
- `execution_edge`: yes for paper
- `evidence_grade`: confirmed paper / official pending
- `repair_hypothesis`: coherent station-day portfolio should prefer reached/central winner and net adjacent labels
- `repair_test_status`: ambiguous

Ближайший контроль — `buenos-aires-2026-08-12-market-lead-12c-adverse-no12`. Тогда система не купила YES12 и открыла NO12, пока рынок уже показывал YES12 92–96%; exact source догнал рынок позже.

Когорта: два последовательных рассмотренных station-day SAEZ. В 1/2 был adverse market-leading source-lag, в 1/2 правильная центральная корзина была взята рано. Это маленькая локальная когорта, а не оценка общей частоты.

Этот случай **поддерживает желаемое поведение**, но не доказывает, что его вызвал вчерашний repair: вход 06:55Z произошёл до новых integrity/activation boundaries. Поэтому статус причинной проверки ремонта — `ambiguous`, а не `fixed`.

Сохраняемый safeguard: exact station/date/unit identity, settlement-authority fail-closed и paper-only monetary permission.

## 9. Контрфактуалы

| Сценарий | Разрешённая информация | Действие | Результат | Валидность |
|---|---|---|---:|---|
| Actual TP25/50/90 | Только данные на входе и последующие реальные bids | Один YES10, альтернативные exits | +$0.26073 / +$0.55473 / +$1.14812 | Высокая paper |
| Actual HOLD mark | Те же данные; без official settlement | Держать до bid95¢ | +$3.69812 mark | Высокая mark, не realized |
| `$10` вход | Тот же atomic-book | 48.5714 shares по avg20.588¢; total с fee $10.39706 | Выход не назначается задним числом | Высокая только для entry fill |
| No trade | Те же данные | Пропуск | $0 | Валидный контроль |
| Покупка по самому низкому тиковому значению графика | Только скриншот | Нельзя доказать доступный объём | Не считается | Hindsight-only |

## 10. Следующий честный тест

**Гипотеза:** frozen `MODEL_REVISION/PERSISTENT_VALUE` cohort сохраняет положительный after-cost official PnL после дедупликации token/trigger, а station-day netting уменьшает убыток соседних верхних корзин.

- Сэмпл: следующие 20 независимых official station-day с model revision, где `$1` удовлетворяет min-size и depth.
- Метрики: official after-cost PnL; PnL без крупнейшего победителя; Brier/calibration P10; доля adverse adjacent exposure; TP25/50/90/HOLD по одной и той же позиции.
- Успех: положительный PnL и без крупнейшего победителя, отсутствие двойного счёта, upper-adjacent exposure не ухудшает station-day result.
- Стоп: отрицательный PnL после 20 official cases, систематическая верхняя ошибка или невозможность доказать execution.
- Изменение live/threshold по этому одиночному кейсу запрещено.

## 11. Статус

**Confirmed paper capture; official settlement pending.**

Следующий артефакт, способный изменить вердикт: официальный SAEZ daily-history closeout и синхронный book/cursor в момент поздних качелей.
