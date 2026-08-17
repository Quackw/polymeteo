# Лондон / EGLC — 2026-08-17, дешёвый 27°C сохранён, lifecycle заперт на 24°C, operational max28 конфликтует

## Что проверяем

**Утверждение:** Polymeteo причинно увидела и технически могла купить
`YES 27°C` дешевле 10¢ до позднего роста этой корзины к 99.9%.

**Вердикт: PROVEN для broad paper receipt и исполнения, но не для основной
lifecycle-позиции и не для официальной прибыли.** В `station_max_jump` сохранены
две исполнимые paper-книги `YES27`: средний ask 4.424779¢ в 11:37:47Z и
8¢ в 12:19:59Z. Вторая возникла после перехода max25→26 при
`HEATING_CONTINUES`, то есть причинная погодная опора существовала до позднего
market lock. Однако canonical lifecycle уже занял единственный station-day
slot корзиной 24°C и отклонил `YES27` по причине
`one_transition_position_per_station_date`. Официальный closeout ещё не
наступил.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что подтверждает | Класс / уверенность |
|---|---|---|
| Screenshot full market, SHA256 `0c306292…` | UI показывает 27°C 99.9%; поздний подъём прошёл через несколько откатов | observed / high для UI; не fill и не official |
| Screenshot `YES26`, SHA256 `cc213dc…` | 26°C поднималась примерно к 75%, затем упала к 0 | observed / high для UI; cursor clock отсутствует |
| `server68:outputs/station_max_jump_forward_cohort_v1/state.json` | Точные causal receipts YES27 по 4.424779¢ и 8¢, depth, min-size, fee, shares | corroborated / high |
| `server68:outputs/station_jump_transition_lifecycle_v1/state.json` | Canonical position YES24; YES27 rejected только из-за занятого station-day slot | corroborated / high |
| `server68:outputs/temperature_ladder_books/latest.json` | Поздний YES27 bid99.9¢; settlement-history EGLC max27; fast-current и aviation path retain28 | corroborated / high; provisional weather data |
| `server68:outputs/official_weather_closeouts/latest.json` | `NO_EVIDENCE`, `station_day_registered_closeout_not_due` | corroborated / high |

PNG созданы `2026-08-17T17:31:30Z` и `17:31:52Z`. Станция EGLC
работает в `Europe/London` (UTC+1 в эту дату). Ось самого графика не имеет
cursor timestamp, поэтому точный clock начала рыночного переворота неизвестен.

## Что происходило

| UTC / London | Что было известно тогда | Рынок и действие Polymeteo | Вывод |
|---|---|---|---|
| 09:25:14 / 10:25 | operational max22→23 | YES24 paper entry, avg ask1.9¢, total `$1.04905` | Canonical lifecycle занимает единственный slot корзиной24 |
| 10:05:12 / 11:05 | max23→24 | YES25 ask21¢, `$1` не проходит minimum5 | Winner ещё не определён; 24-slot сохраняется |
| 11:35:02 / 12:35 | max24→25, fifth layer `COOLING_STARTED` | Broad `JUMP_PLUS_2 YES27`: bid3¢/ask4¢, avg4.424779¢, 22.6 shares, depth `$4292.33`, total `$1.04779` | Дешёвая книга реальна, но погодная уверенность слабее из-за cooling verdict |
| 12:14:58 / 13:14 | max25→26, `HEATING_CONTINUES`, expected peak window | Broad `JUMP_PLUS_1 YES27`: bid6¢/ask8¢, 12.5 shares, depth `$1004.06`, total `$1.046` | Самое чистое причинное доказательство: следующий градус и нагрев подтверждены |
| 12:19:59 / 13:19 | Lifecycle оценивает тот же YES27 | rejected: `one_transition_position_per_station_date` | Это архитектурный slot-lock, не ошибка исполнения и не отсутствие сигнала |
| 13:04:50 / 14:04 | operational max26→27 | YES27 уже bid32¢/ask42¢ и `$1` ниже min5; YES28 paper4¢ | Рынок начал переоценку; дешёвое окно уже прошло |
| 15:20Z / 16:20 | settlement-aligned WU history впервые фиксирует 27°C | WU intraday high-water27 | 27 становится settlement-aligned reached bucket, но официально ещё provisional |
| 16:14:41 / 17:14 | fast/aviation path сообщает max28 | broad paper entries YES28 по2¢, YES29 и ≥30; WU intraday max остаётся27 | Operational-only 28 проник в jump candidate path; конфликт нельзя превращать в settlement truth |
| 17:30–17:31 / 18:30–18:31 | WU history всё ещё max27; latest YES27 bid99.9¢ | screenshot показывает 27°C 99.9% | Displayed winner-like basket совпадает с ранним broad receipt; official pending |

## Альтернативные объяснения

1. **Рынок отреагировал на достижение 27°C.** Наиболее вероятно: WU exact EGLC
   фиксирует 27°C, а поздний market leader совпадает с этой корзиной. Точный
   lag в минутах не доказан из-за отсутствия cursor-time.
2. **Поздний скачок вызван тонкой книгой или единичной сделкой.** Полностью не
   исключено графиком, но слабее: сохранённая поздняя книга имеет bid99.9¢ и
   существенную bid depth, то есть near-lock не является только mid-price.
3. **28°C действительно была достигнута.** Operational/aviation path так
   сообщает, но settlement-aligned WU retained history максимум27. До
   official closeout 28 нельзя ни молча принять, ни окончательно объявить
   ошибкой источника; затронутые 28/29/≥30 кандидаты должны быть quarantined.

## Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | **PROVEN для переходной гипотезы; official pending** | max25→26 и `HEATING_CONTINUES` поддерживали ровно следующий 27 | поздний operational28 конфликтует с settlement history27 |
| Timing | **PARTIAL/strong** | 8¢ causal receipt существовал до screenshot99.9%; 4.42¢ ещё раньше | точный первый market-rotation clock неизвестен |
| Execution | **PROVEN для broad paper** | exact ask ladder, 12.5 shares, min5, depth `$1004`, fee и book hash | canonical lifecycle не принял receipt |

## Что взяли и упустили

- **Broad station-jump paper:** `YES27` действительно сохранён как исполнимый
  paper receipt дважды. Эти receipts пересекаются по одному EGLC/date/token и
  не складываются.
- **Canonical lifecycle:** фактически держит `YES24` по1.9¢. `YES27` не стал
  canonical position и не получил TP25/50/90 lifecycle.
- **26°C:** это не очевидный дешёвый вход снизу. На причинном max25→26 её ask
  был76¢ и фиксированный `$1` не проходил minimum order. Графический рост к
  ~75% сам по себе не создаёт выгодную сделку.
- **Теоретический поздний mark:** для самого раннего receipt YES27 по4.424779¢
  при доказанном bid99.9¢ derived mark после оценочной exit fee равен примерно
  `+$21.5285`. Для receipt по8¢ — `+$11.4409`. Это **не realized TP, не
  official settlement и не две отдельные прибыли**.
- **Official settlement:** pending. Реальный ордер не отправлялся.

## Связь с прошлыми случаями

Ближайший механизм — Тель-Авив 17 августа, Сан-Франциско и Мехико 16 августа:
во всех случаях сильный поздний кандидат не заменил раннюю canonical корзину.
В hand-reviewed lifecycle-gap когорте теперь `5/5` случаев (Джидда,
Сан-Франциско, Мехико, Тель-Авив, Лондон) содержат wrong-token slot lock.
Когорта отобрана по уже замеченному механизму и не является оценкой частоты на
всех рынках.

Source-role конфликт также повторяет Тель-Авив 17 августа: settlement-aligned
history поддерживает рыночную корзину, а operational-only maximum уходит на
градус выше. Для самого Лондона это третий hand-reviewed source-integrity кейс
после 3 и 13 августа; механизмы не полностью идентичны, поэтому корректный
вывод — `3/3 reviewed London source-conflict cases`, а не общая частота.

## Проверка прежнего исправления

Broad capture и atomic execution сработали: нужный token, timestamped book,
minimum order и depth сохранены. Не сработал следующий мост — promotion
accepted receipt в единый lifecycle. Source labels также сохранились, но
operational28 всё ещё создал broad paper candidates. Поэтому единый ремонт
`unified lifecycle v2 + strict source-role barrier` получает статус
`supported as necessary / forward implementation not_tested`, а не `fixed`.

## Следующий честный тест

В новой frozen forward-когорте:

1. сохранять все causal receipts immutable;
2. разрешать замену раннего station-day slot только позднее достигнутой
   settlement-authorized корзиной, без знания будущего результата;
3. передавать upgraded position в единый TP25/50/90 lifecycle;
4. operational-only high-water использовать для movement/jump evidence, но
   запрещать ему повышать settlement bucket; при конфликте локально
   quarantined только затронутый candidate;
5. считать одну station/date/token экономическим риском и отдельно показывать
   realized TP, open mark и official settlement.

Метрика: доля поздних settlement-authorized upgrades, созданных до market
repricing с доказанным bid/ask, и PnL после official closeout без крупнейшего
winner. Stop condition: хотя бы один upgrade, вызванный operational-only
источником, либо дублированный economic exposure.

## Learning fingerprint

- `case_id`: `london-2026-08-17-captured-27c-broad-slot-lock-false-28c`
- `station_icao`: `EGLC`
- `weather_regime`: intraday heating 22→27 / late operational upper conflict
- `information_trigger`: max25→26 with HEATING_CONTINUES
- `failure_layer`: lifecycle + source authority
- `failure_mode`: early wrong-token slot lock; operational-only max promotes upper paper candidates
- `opportunity_status`: broad captured and executable; canonical missed
- `weather_edge`: yes for transition; official outcome pending
- `timing_edge`: yes before late near-lock, exact lag pending
- `execution_edge`: yes for broad paper receipt
- `evidence_grade`: partial pending official settlement
- `repair_hypothesis`: unified lifecycle v2 with strict settlement-authority upgrade barrier
- `repair_test_status`: not_tested

## Статус

`partial / YES27 broad capture and execution proven / canonical slot locked on
YES24 / realized TP zero / open mark only / operational28 conflict / official
closeout pending`.
