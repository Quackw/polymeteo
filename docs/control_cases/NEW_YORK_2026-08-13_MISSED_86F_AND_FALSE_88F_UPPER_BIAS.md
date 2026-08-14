# Нью-Йорк / KLGA — 2026-08-13, пропущенный 86–87°F и повторное смещение вверх

## Что проверяем

**Claim under test:** Polymeteo мог причинно и исполнимо купить `YES 86–87°F`
до позднего движения рынка, но этот вход был потерян из-за слишком строгого
фильтра.

**Вердикт: CONTRADICTED для положительного after-cost входа; PARTIAL для
итогового исхода.** В девяти сохранённых оценках `YES 86–87°F` модель ни разу
не давала вероятность выше исполнимой средней ask: от `19.19% против 46¢`
заранее до `56.20% против 74–78¢` после достижения `86°F`. Поэтому система
правильно не создала paper-вход с отрицательным расчётным edge. Screenshot
показывает `86–87°F` около `98%`, но официальный KLGA closeout ещё не наступил,
так что назвать корзину официальным победителем пока нельзя.

При этом найден настоящий повторяющийся промах: поверхность вероятностей долго
держала слишком много массы выше — на `88–89°F` и `90–91°F` — и лаборатория
открыла `YES 88–89°F` по `20¢`. Текущий исполнимый mark этой позиции около
`-$0.99248`. Это повтор механизма Нью-Йорка 11 августа: после приближения к
центральной достигнутой корзине система недостаточно быстро уменьшает
вероятность ещё одного температурного шага.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `4d4d8814...7e16803` | `86–87°F` завершает доступный график около 98%; `84–85°F` поздно вспыхнул и обнулился | Screenshot / medium; без cursor, timezone и стакана |
| `weather_reprice_strategy_lab_v1/evaluation_archive.sqlite3` | 179 причинных оценок KLGA за дату; 9 оценок YES86, ни одной с положительным edge; 4 фактические entry groups в других корзинах | Frozen evaluation archive / high |
| `weather_reprice_strategy_lab_v1/state.json` | Entry, fee, shares, policy lanes и исполнимые marks четырёх underlying opportunities | Frozen paper accounting / high |
| `official_weather_closeouts/latest.json` | На момент проверки closeout ещё `NO_EVIDENCE: station_day_registered_closeout_not_due` | Official closeout passport / high |

`NO_EVIDENCE` здесь означает только «официальный расчёт ещё не наступил», а не
отсутствие рыночных данных или ошибку сервера.

## Хронология причинной оценки 86–87°F

| UTC / New York local | Известная погода и P модели | Исполнимая средняя ask | Решение |
|---|---:|---:|---|
| Aug 12 16:10 UTC / 12:10 | ранняя поверхность: P86 `19.19%`, mean около `30.23°C`; масса смещена к 88–90°F | `46¢` | reject: отрицательный edge |
| Aug 13 14:28 UTC / 10:28 | P86 `42.73%` | `66¢` | reject |
| 15:28 UTC / 11:28 | P86 `42.79%`; retained max около `82°F` | `61¢` | reject |
| 18:20 UTC / 14:20 | retained max около `84°F`, P86 `47.23%` | `69¢` | reject |
| 19:00 UTC / 15:00 | retained max около `85°F`, P86 `55.42%` | `81¢` | reject |
| 20:00 UTC / 16:00 | exact/retained max достиг `86°F`, P86 `56.20%` | `78¢` | reject |
| 20:25–20:29 UTC / 16:25–16:29 | P86 вырос до `61.65%` | `73–74¢` | reject |
| 21:03–21:30 UTC / 17:03–17:30 | рынок почти завершил repricing | `89–98¢` | reject |

Причины отказа повторялись: `expected_settlement_edge_below_floor`,
`entry_average_ask_above_cap` и/или `entry_order_minimum_not_met`. Это не
потеря сделки из-за одного случайного health-фильтра: основной разрыв был между
нашей вероятностью и рыночной ценой.

## Что лаборатория действительно открыла

Пять exit-policy lanes каждой строки — альтернативные выходы одного entry
group, а не независимые сделки.

| Entry family | Корзина | Время UTC | Средняя ask | Model P | Лучший/последний доказанный результат |
|---|---|---:|---:|---:|---:|
| `EARLY_RUN_MATCHED` | `≥94°F` | Aug 12 19:25 | `0.8788¢` | `7.05%` | последний mark около `-$0.94145` |
| `REMAINING_HEAT_BUDGET` | `80–81°F` | Aug 13 06:25 | `0.6958¢` | `1.27%` | mark около `-$0.77086` |
| `PERSISTENT_VALUE_TOP2` | `88–89°F` | Aug 13 09:45 | `20¢` | `29.47%` | max exit `+$0.16312`; текущий mark `-$0.99248` |
| `PRICE_RECHECK_REACHED` | `82–83°F` | Aug 13 16:25 | `1¢` | `4.86%` | выходная цена пока не доказана |

Итого система не «ничего не видела»: она видела рынок и исполняла paper
кандидаты, но направляла капитал в хвосты и соседние диапазоны, тогда как
центральная `86–87°F` оставалась дороже её оценки.

## Три преимущества

| Edge | Есть? | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **no для 86–87; adverse upper bias** | P86 всегда ниже ask; P88 достаточно высока для реального paper entry | официальный исход Aug13 ещё pending |
| Timing | **no для winner; yes для наблюдения** | оценки шли весь день, но модель догоняла рынок | screenshot не задаёт точное время каждой линии |
| Execution | **yes для сохранённых entries; no positive edge для 86** | books, fees, minimum-size и marks frozen | глубина screenshot сама по себе ничего не доказывает |

## Почему это повтор, а не новый одиночный баг

11 августа KLGA дал официальный максимум `87°F`. Тогда ранний `YES 86–87°F`
был удачно куплен по `20¢`, но после достигнутых `87°F` система ошибочно
открыла `YES 88–89°F` по `17¢` и проиграла official HOLD. 13 августа снова
возникло смещение к `88–89°F`, и эта корзина была куплена по `20¢`, пока
центральная 86–87°F оставалась недооценённой моделью.

В узкой сопоставимой когорте KLGA это `2 из 2` разобранных дней с upper-bucket
overbelief. Только Aug11 уже имеет официальный settlement; Aug13 остаётся
forward-pending. Контроль 3 августа показывает adjacent repricing как рыночное
явление, но остаётся screenshot-only и не входит в доказанную частоту.

## Что сработало правильно

1. Система не купила 86–87°F задним числом по цене выше своей вероятности.
2. Поздний ложный всплеск 84–85°F не стал paper-входом без свежего
   settlement-authorized maximum.
3. Все позиции остались paper/shadow; live, orders, risk и Telegram не менялись.
4. Entry groups и exit policies можно дедуплицировать, поэтому пять линий не
   превращаются в пять фиктивных прибылей.

## Learning fingerprint

- `case_id`: `new-york-2026-08-13-missed-86f-false-88f-upper-bias`
- `station_icao`: `KLGA`
- `weather_regime`: native-F summer heating, central reached bucket, late upper-step question
- `information_trigger`: gradual KLGA max increase from 82°F to 86°F
- `failure_layer`: probability calibration and cross-bucket selection
- `failure_mode`: model underweighted 86–87°F while retaining excessive mass on 88–91°F and cheap tails
- `opportunity_status`: apparent graph winner missed, but no proven positive model edge; adverse 88–89°F entry captured
- `weather_edge`: no for 86–87°F
- `timing_edge`: no for a profitable winner entry
- `execution_edge`: proven only for other selected buckets
- `evidence_grade`: strong causal evaluation and paper books; official outcome pending
- `repair_hypothesis`: conditional reached-vs-next calibration by exact max, remaining time, peak phase and recent slope
- `repair_test_status`: `recurrence_supported_forward_paper_pending`

## Следующий честный тест

1. Не ослаблять price/depth/fee/minimum-order gates: они корректно запретили
   отрицательный edge по 86–87°F.
2. В frozen paper-контуре сравнивать `REACHED_BUCKET_RECEIVER` с
   `OVERSHOOT_NEXT`, используя exact KLGA maximum, минуты до конца окна,
   peak phase и recent heating slope.
3. После reached max пересчитывать соседние upper buckets условно, а не брать
   безусловную дневную probability surface.
4. Отдельно калибровать cheap extreme tails (`≥94°F`) и запрещать им маскировать
   отсутствие центральной вероятности без достаточной run-matched выборки.
5. После официального KLGA closeout дополнить этот кейс official winner и
   PnL всех четырёх underlying entry groups.
6. Решение о формуле принимать только после независимой forward-когорты;
   текущий screenshot подтверждает направление ремонта, но один не разрешает
   менять production/live логику.
