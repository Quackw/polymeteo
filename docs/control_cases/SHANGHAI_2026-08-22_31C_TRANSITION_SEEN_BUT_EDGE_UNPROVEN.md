# Шанхай / ZSPD — 2026-08-22, переход 30→31 был виден, но прибыльность входа не доказана

## Простой итог

Скрин выглядит как очередной большой пропуск: корзина `30°C` поднималась почти
до 90%, затем обнулилась, а `31°C` закончила около 99.5%. Внутренние архивы
показывают более точную картину.

Polymeteo не пропустил сам погодный переход. Оперативный источник ZSPD увидел
29°C в 08:10, 30°C в 12:10 и 31°C в 16:10 по Шанхаю. После 30°C система за
3m40s сформировала причинный пакет и сохранила стакан: YES31 стоил `24/30¢`.
FULL оценивал достижение следующего градуса в `36.73%`, SIMPLIFIED — в
`30.66%`. Это реальное раннее окно наблюдения, но не доказанная прибыльная
сделка: преимущество FULL над ask было около 6.7 процентного пункта до комиссии,
а SIMPLIFIED почти совпадал с рынком. Исполнимый последующий выход по bid и
официальный результат на момент разбора отсутствуют.

Старая бумажная линия уже открыла `YES28` по 0.1¢ в 08:06 local и оставила его
OPEN. Это ранняя достигнутая корзина, которая потом проиграла 31°C. Однако
нельзя утверждать, что именно она заблокировала сделку YES31: Transition V2
работал read-only и не имел права создавать экономическую позицию независимо
от старого владельца.

**Вердикт по утверждению «была причинная, исполнимая и явно выгодная сделка
YES31 до скачка»: PARTIAL.** Причинный погодный сигнал и ask30¢ доказаны;
положительная прибыль после всех затрат и исполнимый выход не доказаны.

## Источники и их роль

| Источник | Что он доказывает | Класс |
|---|---|---|
| Скрин общего рынка, SHA256 `8db5dafa…` | UI показывает 31°C 99.5%, 32°C ниже1% | observed; не settlement |
| Скрин YES30, SHA256 `95902efe…` | 30°C поздно поднималась примерно к 90%, затем упала к0 | observed; без точного cursor-time |
| WU/Weather.com current API `ZSPD:9:CN` | Последовательность оперативных максимумов 29→30→31 на settlement-aligned станции | causal observation |
| Atomic packages `29/30/31.json.gz` | Same-generation weather, probabilities, token identity и CLOB books | causal / high |
| Transition V2 journal | FULL и SIMPLIFIED для 29→30, 30→31 и 31→32 | causal shadow; no trade authority |
| Experimental portfolio journal/state | Фактическая старая paper-позиция YES28, 20 shares, total cost $0.021 | paper / high |
| Edge/eligibility journals | Аналитическая edge-линия осталась WAITING/REJECTED и не создала позицию | causal diagnostic |

Settlement station — `ZSPD`, timezone `Asia/Shanghai`, нативная единица `°C`.
Оперативный поток использует ту же станцию; конфликта identity здесь нет.

## Причинная временная линия

| UTC / Shanghai | Что увидели | Причинный стакан | Действие |
|---|---|---|---|
| 00:06:46 / 08:06:46 | NOAA running max28; calibrated exact P28=0.57%, mean31.139 | YES28 ask0.1¢, bid отсутствует | Старая линия открыла `CONFIRMED_FACT_LAG_YES YES28`: 20 shares, cost $0.021 |
| 00:10:14 / 08:10:14 | WU зафиксировал новый max29; получено 08:12:42 | 08:12:59: YES29 9/10¢, YES30 38/40¢, YES31 42/47¢ | FULL P(next30)=89.86%, SIMPLIFIED=91.01%; только shadow |
| 04:10:11 / 12:10:11 | WU зафиксировал max30; получено 12:13:38; NOAA ещё max29, BKN, wind12kt, -SHRA | 12:13:51: YES30 70/74¢, YES31 24/30¢, YES32 2/4¢ | FULL P(next31)=36.73%, SIMPLIFIED=30.66%; edge receipt WAITING |
| 08:10:08 / 16:10:08 | WU зафиксировал max31; получено 16:15:40 | 16:15:54: YES31 98/99¢, YES32 0.6/1¢ | Победившая корзина уже переоценена; FULL/SIMPLIFIED для next32 около1.5% |

Задержка observation→causal book составляла примерно 2m45s для 29°C, 3m40s
для 30°C и 5m46s для 31°C. Последний случай превышает цель Weak-Link `≤5m`,
но событие произошло до activation boundary ремонта `08:36:30Z`; поэтому оно
не является проверкой нового контура.

## Что было с погодой

Утром станция достигла 29°C, затем около полудня 30°C. В 12:13 local NOAA всё
ещё отставал на один градус и сообщал broken cloud, ветер 12kt и лёгкий ливень.
Несмотря на неблагоприятные признаки, до верхней границы ожидаемого окна пика
оставалось около 110 минут. Поэтому переход 30→31 был возможен, но не очевиден.

В 16:10 local оперативный источник уже увидел 31°C. Это доказывает достигнутый
градус, а не заранее известный финальный максимум. Строгая дневная история и
официальный settlement в сохранённом пакете ещё не были финализированы.

## Что было с моделями и позициями

- Старая experimental paper-линия купила не дальний прогноз 31°C, а уже
  достигнутую дешёвую `YES28`. Позиция остаётся OPEN с `NO_EVIDENCE_missing_bid`.
- FULL и SIMPLIFIED одинаково увидели переход 30→31, но по-разному оценили его:
  `36.73%` против `30.66%`.
- Рыночный ask YES31 был 30%. Следовательно, у FULL был небольшой gross edge,
  у SIMPLIFIED практически не было edge.
- Edge receipt не подтвердил post-decision causal market chain и не создавал
  бумажную сделку. Это соответствует его read-only контракту.
- В проверенных поверхностях не найдено противоположной экономической позиции
  NO31. Экономического конфликта сторон нет.

## Три преимущества

| Преимущество | Статус | Почему |
|---|---|---|
| Погодное | PARTIAL | фактический 30→31 доказан, но до исхода переход имел смешанную физику |
| Временное | PROVEN для наблюдения | book YES31 24/30¢ сохранён за несколько часов до 98/99¢ |
| Исполнительное | PARTIAL | ask/depth причинно сохранены, но полный вход+выход after-cost не восстановлен |

Графическая линия сама по себе не считается TP. Realized paper TP по этому
station-day нет; open mark YES28 также отсутствует из-за missing bid; official
settlement не смешивается с UI 99.5%.

## Связь с прошлыми Шанхайскими случаями

Рассмотрены три подробных station-day: 12, 13 и 22 августа.

- 12 августа: правильный reached27 был пойман, затем открыта ошибочная верхняя29
  на устаревшем timing state.
- 13 августа: reached29 пришёл слишком поздно для дешёвого входа; линии 30–31
  дали отрицательные marks.
- 22 августа: оперативный источник и causal book уже сработали быстро на
  30→31, но экономическая линия осталась старой reached-bucket позицией28, а
  Transition V2 был только наблюдательным.

Повторяется не один и тот же баг, а общий разрыв между хорошим наблюдением
прогрева и единым экономическим lifecycle. В узкой выборке 3/3 дней это видно,
но механизмы различаются; универсальный торговый фильтр из этого делать нельзя.

## Решение по ремонту

**ПОКА НАБЛЮДАЕМ.** Новый ремонт по одному этому скрину не нужен.

1. Market-identity и fresh-first weak-link ремонты уже имеют отдельные границы,
   но этот переход случился до них и не может подтвердить исправление.
2. Следующие два естественных post-boundary события должны доказать полный путь
   reached→FULL/SIMPLIFIED→book≤5m без новых сделок.
3. Отдельно в исследовании сравнивать старый reached-bucket owner с shadow
   30→31, не складывая их PnL и не приписывая Transition V2 старую позицию.
4. Нужен причинный bid/depth после входного окна, прежде чем называть этот кейс
   упущенной прибылью.

Ничего не менялось в bucket selection, sizing, TP, owner, действующей cohort или
PnL accounting. Live, orders, risk и Telegram остались выключены.

## Learning fingerprint

- `case_id`: `shanghai-2026-08-22-31c-transition-seen-edge-unproven`
- `station_icao`: `ZSPD`
- `claim_under_test`: causal executable and economically justified YES31 before reprice
- `weather_regime`: humid broken-cloud midday with light shower, later reheating to31
- `information_trigger`: operational reached30 followed by exact-next31 assessment
- `failure_layer`: economic ownership / proof-complete edge lifecycle
- `failure_mode`: early reached28 paper owner coexists with read-only transition31 evidence
- `opportunity_status`: timing opportunity observed; profit opportunity unproven
- `evidence_grade`: causal weather+entry book high; exit+official incomplete
- `repair_hypothesis`: none new; validate existing weak-link and identity boundaries
- `repair_test_status`: forward canary pending

