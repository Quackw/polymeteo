# Лакхнау / VILK — 2026-08-18, причинный YES31 пойман, lifecycle отдан YES32

## Короткий вывод

**Утверждение:** Polymeteo увидела и могла бумажно купить `YES 31°C` до
поздней вертикали рынка.

**Вердикт: PROVEN для causal broad paper-входа и исполнения; PARTIAL для
основного lifecycle; official settlement pending.** При переходе station max
`28→30°C` система сохранила точный next-degree `YES31` по среднему ask `17¢`:
`5.88235294` shares, полная стоимость `$1.0415`, ask depth `$924.58`. Через
примерно 35 минут станция достигла 31°C, а доказанный bid стал `87¢`. Но
canonical transition lifecycle открыл только `YES32`, поэтому правильный
`YES31` не получил TP25/50/90-сопровождение.

Live trading, orders, risk и Telegram не менялись.

## Хронология

| UTC / Lucknow local | Что знала система | Рынок / действие | Значение |
|---|---|---|---|
| 07:08:55 / 12:38 | max `27→28°C`, expected peak, `COOLING_STARTED`, active precipitation widened peak window | `YES28` broad paper по18¢; `YES29` и `YES30` blocked minimum | Ранний сигнал ещё неоднозначен |
| 08:58:44 / 14:28 | max `28→30°C`, jump2; p50 peak уже позади на74 минуты, но precipitation window остаётся широким | exact-next `YES31` broad paper: bid9¢ / ask17¢, 5.8824 shares, cost `$1.0415`; `YES32` +2 broad paper по≈3.52¢ | Правильный соседний градус причинно сохранён до движения |
| 09:38:40 / 15:08 | max `30→31°C` | `YES31` bid87¢ / ask90¢; canonical lifecycle открывает `YES32` по12¢ | Движение31 доказано стаканом, но ownership ушёл в следующий градус |
| 09:46+ / 15:16+ | max остаётся31 | lifecycle отслеживает только token `YES32`; позднее его bid падает почти к нулю | Правильный YES31 остаётся без выхода, а соседний риск сопровождается |
| 18:00:58 / 23:30 | пользовательский screenshot | 31°C displayed99.9%; 30°C ранее кратко поднималась примерно к80% и обнулилась | Скрин подтверждает рыночный исход, но не заменяет official settlement |

## Что произошло по времени, градусу и корзинам

- `30°C` была промежуточной корзиной: отдельный график показывает поздний
  всплеск примерно к80% и последующее падение к0%.
- `31°C` была точным следующим градусом при известном max30. Она была доступна
  по17¢ до физического достижения и затем получила исполнимый bid87¢.
- `32°C` была дешёвой корзиной +2. Broad observer сохранил и её, а canonical
  lifecycle позже назначил владельцем именно её, когда max уже стал31.
- Это не доказывает, что 31°C официально settled: на момент разбора official
  closeout в project state отсутствует; `99.9%` — только отображение рынка.

## Увидела ли это система и был ли вход исполним

Да. Статус `PAPER_ENTRY` содержит точный token, timestamp, bid/ask, полную
лестницу исполнения, minimum5, fee и depth. Причинный вход был не
реконструирован задним числом.

При доказанном bid87¢:

- gross proceeds: `$5.117647`;
- предполагаемая exit fee5%: `$0.255882`;
- net proceeds: `$4.861765`;
- executable mark после entry cost: **`+$3.820265`**.

Это **open executable mark**, не realized paper TP и не official PnL.

## Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | **PROVEN для достижения31; official pending** | max28→30, exact-next31, затем max30→31 | terminal outcome ещё не подтверждён official settlement |
| Timing | **PROVEN** | ask17¢ в08:58–09:04Z до bid87¢ около09:40Z | окно короткое, около35 минут |
| Execution | **PROVEN для broad paper** | 5.8824 shares, ask17¢, depth `$924.58`, fee и book hash | canonical lifecycle не принял receipt |

## Почему взяли и почему всё равно пропустили прибыль

Broad station-jump observer сделал свою работу: купил правильный `YES31` на
бумаге. Minimum order не мешал. Но downstream lifecycle имел только одну
позицию VILK18 — `YES32`, открытую после достижения31. В adaptive, generic,
weather-first bridge и Cycle6 state отдельного VILK18-владельца для31 нет.

VILK остаётся `shadow-only`, поэтому отсутствие live/strict продвижения —
правильная защита источника. Исправлять нужно не settlement gate, а shadow
evidence lifecycle: правильный causal receipt обязан получать единственного
владельца и TP-наблюдение, даже если торговое влияние запрещено.

## Прибыль и учёт

- **Realized paper TP YES31:** `$0`.
- **Open executable mark YES31:** `+$3.820265` после расчётных entry/exit fees.
- **Canonical lifecycle:** только `YES32`; его результат нельзя складывать с
  YES31 как независимую стратегию — это один VILK/date economic risk.
- **Official settlement:** pending.
- **Real orders:** отсутствуют.

## Повторяемость и ремонт

Кейс повторяет Лондон18 и Нью-Йорк17 по общей теме: правильная корзина
существует в causal observer, но downstream ownership достаётся соседнему
верхнему градусу. Отличие Лакхнау: правильный YES31 уже прошёл minimum order и
имеет полноценный fill proof. Значит, новый денежный лимит здесь ничего не
исправит.

`weather_first_lag_receiver_v1` активирован в07:20Z, но отдельного VILK18
receipt не создал; adaptive receiver также не потребил VILK18. Новый generic
orchestrator активирован только в18:00:34Z, после движения, поэтому этот кейс
не является его честным forward-тестом.

Следующий frozen shadow-тест:

1. на каждом jump выбрать одного владельца между current/reached, exact-next
   и +2 до сравнения цены;
2. exact-next с causal heating/jump evidence имеет приоритет над дешёвым +2,
   но не получает торговых полномочий для shadow-only station;
3. при достижении выбранного градуса передать ту же позицию в TP25/50/90;
4. continuation на следующий градус вести отдельным station-day risk, не
   заменяя уже выигравший receipt;
5. market и limit execution считать отдельно, все роли дедуплицировать.

## Learning fingerprint

- `case_id`: `lucknow-2026-08-18-causal-31c-captured-32c-owned`
- `station_icao`: `VILK`
- `weather_regime`: precipitation-widened late jump 28→30→31 after nominal peak
- `information_trigger`: max28→30 jump2 with exact-next YES31 causal book
- `failure_layer`: observer-to-canonical lifecycle ownership
- `failure_mode`: correct YES31 broad paper receipt orphaned while canonical lifecycle owns YES32
- `opportunity_status`: captured and executable; no realized TP; official pending
- `evidence_grade`: partial overall, capture/timing/execution proven
- `repair_test_status`: old bridge/adaptive consumption weakened; generic not_tested after boundary

## Статус

`PARTIAL overall / YES31 causal capture+execution PROVEN / canonical ownership
miss PROVEN / realized TP zero / official settlement pending`.
