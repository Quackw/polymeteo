# Мюнхен / EDDM — 2026-08-17, пропущенный YES 27°C и поздний вход YES 26°C

## Что проверяем

**Утверждение:** финальный лидер `YES 27°C` был доступен ниже `10¢`, но
Polymeteo не превратил раннее нагревание в эту корзину до переоценки рынка.

**Вердикт: PARTIAL.** Исполнимость дешёвого YES27 доказана: минимальный ask
`6.8¢`, $1 полностью исполнялся примерно по `6.83¢`; ещё в `07:35Z` — по
`8.75¢`. Но тогда settlement-aligned максимум был только `23°C`, а будущий
перескок `24→26°C` и итоговые 27°C ещё не были известны. Execution edge —
PROVEN, ранний selector/weather edge — PARTIAL. Cycle6/rotation/lag YES27 не
открыли.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Полный скрин, SHA256 `c0fcdd2e…` | UI: 27°C 99.3% после позднего вертикального роста | Observed / high для UI |
| Скрин YES26, SHA256 `2ad2ff48…` | YES26 поднимался примерно к50%, затем упал к0 | Observed / high для UI |
| server68 ladder replay, YES27 | ask минимум6.8¢; $1 fill6.831683¢; позднее bid99.1¢ с глубиной | Corroborated / high |
| station jump cohort, EDDM | 23→24 в08:23:59Z; 24→26 в09:53:55Z | Corroborated / high |
| jump cohort baskets | после второго jump: YES26 paper0.1¢, YES27 ask89.3¢/min-order block, YES28 paper11.93¢ | Corroborated / high |
| official state | exact token payout отсутствует | NO_EVIDENCE / pending |

Файловые времена: `2026-08-17T12:51:31Z` и `12:51:58Z`. Станция EDDM,
timezone `Europe/Berlin`; timezone графика неизвестен.

## Хронология

| UTC | Что было известно | Рынок | Действие системы |
|---|---|---|---|
| 05:35 | max около23°C; winner неизвестен | YES27 ask6.8¢, $1 fill | сигнала на +4 нет |
| 07:35 | max около23°C | YES27 $1 VWAP8.75¢ | окно есть, causal terminal selector не доказан |
| 08:23–08:25 | jump23→24; `HEATING_LIMITED`, до median peak ~329 мин | observer сохраняет current/+1/+2; YES27 остаётся +3 | YES27 candidate не сохранён |
| 09:50 | перед новым receipt | YES27 ask23.5¢ / bid9.8¢ | окно уже сжимается |
| 09:53–09:56 | прямой jump24→26; transition context `NO_EVIDENCE` | YES27 около09:55 уже ask92.6¢ | +1 обнаружен после переоценки; min-order block |
| 09:56 | max26 известен | YES26 ask0.1¢ без bid; YES28 ask11.93¢ | broad observer открывает YES26 и YES28 |
| 11:35 | рынок определился | YES27 bid99.1¢ / ask99.6¢ | выход исполним, позиции нет |
| 12:51 | скрины | UI27 99.3%; YES26 около0 | official pending |

## Что взяли и упустили

- `YES27`: **missed by coverage/selector**. Дно исполнимо, но причинный ранний
  выбор корзины только PARTIAL.
- `YES26`: paper entry по `0.1¢` уже после показанного роста и обвала. Это не
  захваченный TP и не прибыль.
- `YES28`: paper entry около `11.93¢`; на скрине корзина ниже1%, official pending.
- Main Cycle6, rotation и lag Мюнхен не торговали; live/orders/risk выключены.

Контрфакт для масштаба: $1 по VWAP `6.831683¢` и выход по bid `99.1¢` дал бы
около `+$13.45` после modelled fees. Это **не PnL**: ранняя причинная селекция
27°C не доказана.

## Почему это произошло

Между sparse station reports максимум перескочил `24→26`; будущий 27°C был
дешёвым, пока для схемы являлся `+3`. Когда стал обычным `+1`, рынок уже
перевернулся. Broad observer при этом разрешил current/+2 paper позиции даже
при `transition_heating_verdict_invalid`, сохранив не тот риск.

## Связь с прошлыми случаями

- Пекин 17 Aug: тот же step-skip — terminal/+2 winner был дешёвым до прямого
  station jump и исчез из exact-next pipeline.
- Хельсинки 17 Aug: положительный контроль — observer заранее сохранил будущий
  YES22 как +2 и получил исполнимый рост до97¢ bid.
- Мюнхен показывает границу current/+1/+2, но не разрешает покупать все +3.

## Проверка прежних ремонтов

- Book/depth/minimum-order/fee и atomic identity: **supported**.
- Exact-next Cycle6 не сломан, но не покрывает step-skip.
- Lag/rotation bridge: **weakened here** — к подтверждению +1 задержка закончилась.
- Broad observer сохранил evidence, но selector/eligibility требуют forward test.

## Следующий честный тест

Отдельная frozen shadow-линия `EARLY_TERMINAL_STEP_SKIP_BRIDGE_V1`: при
PROVEN/HEATING_LIMITED jump, большом времени до peak и свежем стакане сохранять
диагностические `+3/terminal` candidates; paper entry только при положительном
causal probability-vs-VWAP edge. Cycle6 не менять. Минимум 20 независимых
station-days; official settlement, realized TP и open mark считать отдельно.

## Learning fingerprint

- `case_id`: `munich-2026-08-17-missed-27c-step-skip-post-spike-26c`
- `station_icao`: `EDDM`
- `failure_layer`: selector coverage / timing bridge
- `failure_mode`: winner remained +3 until sparse step-skip made it +1 after repricing
- `weather_edge`: partial
- `timing_edge`: partial
- `execution_edge`: proven
- `opportunity_status`: executable winner missed; wrong paper baskets captured
- `repair_hypothesis`: `EARLY_TERMINAL_STEP_SKIP_BRIDGE_V1`
- `repair_test_status`: `forward_pending`

## Статус

`PARTIAL causal winner claim / PROVEN cheap execution / PROVEN main-line miss / PROVEN post-spike YES26 entry / official pending`.
