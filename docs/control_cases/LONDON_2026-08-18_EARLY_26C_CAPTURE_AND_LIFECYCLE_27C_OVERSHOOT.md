# Лондон / EGLC — 2026-08-18, ранний YES26 пойман, основной lifecycle ушёл в YES27

## Короткий вывод

**Утверждение:** Polymeteo причинно увидела и могла бумажно купить итоговую
корзину `YES 26°C` до позднего роста рынка примерно к 96%.

**Вердикт: PROVEN для раннего broad paper-входа и исполнения; PARTIAL для
основной стратегии; official settlement pending.** При переходе station max
`23→24°C` система сохранила `YES26` по среднему ask `15¢`: 6.66666667 shares,
полная стоимость `$1.0425`, ask depth `$1023.81`. Позже доказанная книга
показывала bid `96¢`. Но canonical lifecycle не принял этот ранний receipt и
при следующем переходе `25→26°C` открыл уже `YES27` по `11.4¢`; эта позиция
затем имела исполнимый mark около `-0.9144 USD`.

Live trading, orders, risk и Telegram не менялись.

## Хронология

| UTC / London | Что знала система | Рынок / действие | Значение |
|---|---|---|---|
| 12:26:32 / 13:26 | station max `23→24`, expected peak window, `HEATING_LIMITED` | `YES26` bid11¢ / ask15¢, 6.6667 shares, paper entry `$1.0425` | Ранняя выигрышная корзина действительно сохранена до движения |
| 13:26:27 / 14:26 | station max `24→25`, `HEATING_CONTINUES` | `YES26` ask21¢; fixed `$1` не проходит minimum5; `YES27` broad paper по1.4¢ | Exact-next увиден, но canonical ещё не использует adaptive minimum; верхний +2 дешёвый хвост тоже сохранён |
| 14:06:23 / 15:06 | station max `25→26`, скорость около6.01°C/ч | `YES26` уже ask89¢; canonical lifecycle открывает next-degree `YES27` по11.4¢ | Для 26 дешёвое окно закрыто; continuation оказался лишним градусом |
| 14:40:43 / 15:40 | operational и settlement-station history уже подтверждают max26 | `YES26` bid96¢ / ask97¢, bid depth `$282.38` | Ранний YES26 имеет доказанный исполнимый рост, не только линию на графике |
| 14:46:12 / 15:46 | max остаётся26 | `YES27` full-exit average bid≈1.557¢, derived mark `-$0.91444` | Основной lifecycle выбрал соседнюю проигрывающую корзину |
| 17:49 / 18:49 | пользовательский screenshot | 26°C displayed96%, 27°C3.4%; 25°C до этого поднималась примерно к75% и обнулилась | Скрин подтверждает ротацию 25→26, но сам по себе не доказывает fill |

## Что произошло по корзинам

- `25°C` была временным рыночным лидером, а не дешёвой будущей корзиной:
  сохранившийся causal ask уже доходил до 58–81¢, график затем поднялся примерно
  к 75% и упал в ноль.
- `26°C` была правильным ранним опережающим выбором: система взяла её как
  `JUMP_PLUS_2_YES` по15¢ ещё при max24.
- `27°C` стала ошибкой продолжения: новый lifecycle открыл её только после
  достижения26, но дальнейшего градуса не произошло.

## Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | **PROVEN для достижения26; official pending** | max23→24→25→26, быстрый heating receipt и settlement-station history | на раннем входе модель ещё имела `HEATING_LIMITED`, а не точную terminal probability |
| Timing | **PROVEN** | entry12:28Z по15¢ до книги14:40Z bid96¢ | screenshot не содержит cursor clock, но серверные timestamps закрывают разрыв |
| Execution | **PROVEN для broad paper** | exact token, ask ladder, min5, 6.6667 shares, depth и fee | receipt не был promoted в canonical TP lifecycle |

## Прибыль и учёт

- **Realized paper TP по YES26:** `$0`; этот broad observer не провёл TP-выход.
- **Open executable mark:** bid96¢ доказывает возможность выхода; грубая
  прибыль до exit fee относительно полной entry cost — около `$5.36`.
- **Canonical YES27:** открытая paper-позиция с последним доказанным mark
  `-$0.91444`; это отдельная линия, но тот же station-day economic risk.
- **Official settlement:** pending; displayed96% не заменяет официальный
  результат.
- Нельзя складывать hypothetical YES26 mark и YES27 mark как две независимые
  стратегии без явного разделения когорт.

## Повторяемость и ремонт

Кейс повторяет Лондон17, Тель-Авив17 и Стамбул18 по общей архитектурной теме:
нужный receipt существует, но lifecycle либо занят/не принимает его, либо
после нового max переключается ещё на один градус вверх. Новое отличие:
Лондон18 доказывает, что broad capture уже умеет выбрать победившую корзину
заранее; проблема теперь не в отсутствии наблюдения, а в promotion и выборе
между `reached/current` и `exact-next`.

Текущий `causal_transaction_orchestrator_v1` активирован после раннего receipt
YES26, поэтому этот случай **не является честным forward-тестом нового
orchestrator**. Он является frozen pre-boundary control case. Следующий тест:

1. forward-only принимать новые causal receipts после activation boundary;
2. сравнивать `current/reached` и `exact-next` при каждом новом max;
3. не продвигать +2 только из-за дешёвой цены;
4. при достижении выбранной корзины передавать её в единый TP25/50/90 lifecycle,
   а продолжение на следующий градус считать отдельным риском;
5. оценивать market и limit execution отдельно и дедуплицировать station/date/token.

## Learning fingerprint

- `case_id`: `london-2026-08-18-early-26c-capture-lifecycle-27c-overshoot`
- `station_icao`: `EGLC`
- `weather_regime`: midday heating 23→26 then stall
- `information_trigger`: max23→24 with early +2 receipt; later max25→26 heating continuation
- `failure_layer`: promotion / lifecycle basket arbitration
- `failure_mode`: correct early YES26 retained only in broad observer; canonical continuation overshoots to YES27
- `opportunity_status`: YES26 captured and executable; no realized TP; canonical adjacent loss
- `evidence_grade`: partial pending official settlement
- `repair_test_status`: causal orchestrator not_tested because correct receipt predates boundary

## Статус

`PARTIAL overall / early YES26 capture+execution PROVEN / canonical YES27
overshoot PROVEN / realized TP zero / official settlement pending`.
