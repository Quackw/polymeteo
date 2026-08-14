# Шэньчжэнь / ZGSZ — 2026-08-12, 36°C persistent-value reprice

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить `YES 36°C` не
дороже `13¢` до наблюдения 36°C точным settlement-источником и до поздней
переоценки рынка к `99.6%`.

**Вердикт: PROVEN для причинного paper-входа, $1-исполнимости и последующей
исполнимой переоценки; PARTIAL для официального исхода.** Проспективная семья
`PERSISTENT_VALUE_TOP2` открыла `YES 36°C` в `06:25:37Z` (`14:25:37` Asia/
Shanghai) по средней ask `13¢`, когда run-matched вероятность была
`28.882432%`. Через пять минут средняя исполнимая bid достигла `30.95¢`, а
последний доказанный bid — `99.4¢`. Точная запись Lau Fau Shan `36°C` имеет
observation clock `07:00Z` и впервые была получена Polymeteo только
`08:35:06Z`, то есть не могла попасть во вход.

Скрин показывает `36°C 99.6%`, но не официальный settlement. Позиции
paper/shadow, `decision_influence=false`, live/orders/risk/Telegram не
изменялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| `codex-clipboard-7519908e-0ba2-484a-bda4-52f063da07e5.png` | `36°C 99.6%`, `37°C <1%`; поздний провал 36 почти к нулю и вертикальное восстановление | Observed / high; не доказывает fill или settlement |
| Screenshot metadata | Снимок сохранён `2026-08-12T10:12:20Z`, SHA-256 `0e071769...7299` | Observed / high |
| `weather_reprice_strategy_lab_v1/state.json` | Точный entry, probability, same-generation book, depth, fee, policies и marks | Corroborated / high |
| `weather_reprice_strategy_lab_v1/actions.jsonl` | Paper actions были записаны до результата | Corroborated / high |
| `wu_intraday_station_observations/latest.json` | Exact identity `45035 / Lau Fau Shan`, почасовые observation clocks и first-seen clock 36°C | Corroborated / high; open day provisional |
| `airport_degree_transition_shadow_v1/latest.json` | Независимый `NO 35°C` entry с причинной книгой | Corroborated / high; официальный исход pending |

Часовой пояс оси Polymarket неизвестен. Видимая форма графика используется
только качественно; точные решения привязаны к UTC-котировкам server68.

## Что происходило

| UTC / Shenzhen | Что было известно тогда | Рынок | Действие |
|---|---|---|---|
| 06:20:57 / 14:20:57 | running max `34°C`; model mean `34.214°C`; P(35)=30.05%, P(36)=28.88%, P(37)=18.50%; модель и fingerprint стабильны | YES36 bid/ask `21/25¢` | Контекст сохранён, entry ещё нет |
| **06:25:37 / 14:25:37** | Тот же running max34, та же модель и P(36)=28.88%; source clock `06:08:49Z`; exact36 ещё не наблюдался | **bid/ask `12/13¢`; $1 avg ask `13¢`; spread1¢; ask depth $4088; 7.6923 shares ≥ min5** | `PERSISTENT_VALUE_TOP2` открывает пять policy-веток одного entry group; total cost `$1.0435` |
| 06:28:38 / 14:28:38 | Evaluation journal окончательно фиксирует причинный trigger | — | `status=PAPER_ENTRY`, reasons=[] |
| **06:30:56 / 14:30:56** | Новый weather fact ещё не доказан | avg exit bid `30.95¢`, best bid `32¢` | TP25/TP50/TP90 ветки закрываются: каждая `+$1.25507` на отдельной копии $1 policy; это не три складываемые сделки |
| 06:45:39 / 14:45:39 | operational max всё ещё34; post-peak/cooling view | NO35 avg ask `59¢` | Основной Airport contour независимо открывает `NO 35°C`; current mark позже `+$0.67264` |
| **07:00 / 15:00** | Lau Fau Shan фактически печатает `36°C` | receipt ещё не пришёл | Будущий факт, его нельзя переносить в entry06:25 |
| 08:05:39 / 16:05:39 | Exact collector всё ещё не получил 36°C | YES35 avg ask `2.427¢` | Вторая top2-группа ошибочно открывает YES35 |
| **08:35:06 / 16:35:06** | Polymeteo впервые получает exact high-water36 | — | Settlement-station max36 становится causal first-seen |
| 08:50:53 / 16:50:53 | Exact max36 уже известен | YES35 bid `0.1¢` | HOLD35 mark `-$1.00965`; поздний lower-bucket вход оказался плохим |
| 10:12:20 / 18:12:20 | Скрин пользователя | YES36 `99.6%` displayed | Это рыночное подтверждение, не official settlement |
| 10:45:57 / 18:45:57 | Exact max36 удерживается | YES36 bid `99.4¢` | HOLD36 executable mark `+$6.60036`; split-policy mark `+$2.62820` |

## Почему вход сработал

Это был не сигнал «36 уже достигнуто». Механизм был таким:

1. Run-matched поверхность ставила 36°C второй центральной корзиной с
   вероятностью `28.88%`; максимум был ограничен двумя центральными корзинами,
   а не дешёвым дальним хвостом.
2. За пять минут погода и model fingerprint не изменились, но ask36 упала с
   `25¢` до `13¢`.
3. После комиссии $1 entry всё ещё имел положительный expected settlement PnL
   `+$1.17823`.
4. Книга была двухсторонней, $1 полностью исполним, order minimum выполнен,
   глубина и spread сохранены.

Таким образом, система поймала **price dislocation при устойчивой физической
вероятности**, а не вертикальную линию задним числом.

## Альтернативные объяснения

1. **Рынок временно ошибся в соседних корзинах.** Наиболее вероятно: model и
   weather context не изменились, а ask36 за один цикл упала 25→13¢ и через
   пять минут bid вырос к32¢.
2. **Другие участники увидели более быстрый источник.** Возможно для позднего
   роста, но exact Lau Fau Shan clock36 — 07:00Z, после нашего входа; он не
   объясняет entry06:25.
3. **Тонкий стакан или единичная сделка нарисовали график.** Ослабляется
   доказанной $1-книгой, ask depth `$4088` и последующими исполнимыми bids;
   крупный размер всё равно нельзя выводить из $1.
4. **Это просто удача модели.** Не исключено: mean34.214 был ниже победной
   корзины, а P36 была лишь второй. Один выигрыш не доказывает калибровку.
5. **99.6% уже равно официальному выигрышу.** Нет: official status pending и
   WU open-day data provisional.

## Три преимущества

| Преимущество | Статус | Доказательство | Остаточный риск |
|---|---|---|---|
| Weather edge | yes, model-based | P36 28.88% против avg ask13%; probability fixed before move | точность конкретной probability требует forward cohort |
| Timing edge | yes | entry06:25 до observation36 07:00 и first-seen08:35 | причина рыночного падения ask не доказана |
| Execution edge | yes for $1 | two-sided 12/13¢, depth, fee, 7.69 shares≥5 | нельзя линейно масштабировать без slippage |

## Что взяли и что упустили

### Захвачено

- `YES36 PERSISTENT_VALUE_TOP2`: captured and executable.
- Entry: `$1` cash, avg `13¢`, fee `$0.0435`, total cost `$1.0435`.
- TP branches: `+$1.25507` каждая, но это параллельные policy-копии одного
  входа; их нельзя складывать.
- HOLD mark: `+$6.60036`, official settlement ещё не realized.
- Split 50% TP25 + 25% TP90 + 25% HOLD: `+$2.62820` current proven mark.
- Независимый `NO35 POST_PEAK_UPPER_NO`: avg ask59¢, current mark
  `+$0.67264`; это отдельная стратегия, но тот же station-day.

### Ошибки лаборатории

- `YES35 PERSISTENT_VALUE_TOP2`: latest mark `-$1.00965`.
- `YES34 PRICE_RECHECK_REACHED`: latest mark `-$1.03412`.
- `YES≥38 EARLY_RUN_MATCHED`: latest mark `-$0.94399`, хотя раньше был
  краткий proven exit до `+$0.80107`.
- `YES31 STATION_JUMP_LAG`: mark отсутствует.

Поэтому кейс подтверждает прибыльный механизм, но не превращает весь
station-day portfolio в безусловно успешный. Выбирать только победный36
задним числом запрещено.

## Ограниченные контрфакты

| Сценарий | Разрешённая информация | Результат | Валидность |
|---|---|---|---|
| Фактический TP | Контекст06:25 и книга06:30 | `+$1.25507` after costs | PROVEN paper |
| Фактический HOLD mark | Та же entry, bid99.4 | `+$6.60036` | PROVEN executable mark, не settlement |
| Split | Заранее заданные 50/25/25 stages | `+$2.62820` current mark | PROVEN paper |
| Ждать exact36 proof | First-seen08:35 | дешёвое окно уже упущено | valid no-lookahead comparison |
| Купить по линии графика | Неизвестная bid/ask/depth | pending | invalid as execution claim |

## Связь с прошлыми случаями

Ближайшие случаи:

- `SHENZHEN_2026-08-11_LAU_FAU_SHAN_37C_HEATING_MOMENTUM`: правильный upper
  transition37 был взят по14¢, но позднее лаборатория ошибочно открыла lower36
  из-за задержки exact receipt.
- `SHENZHEN_2026-08-04_31C_TRANSITION_AND_32C_COLLAPSE`: upper32 не состоялся,
  победил lower31; причинная entry-реконструкция осталась NO_EVIDENCE.

В reviewed Shenzhen adjacent-degree cohort сейчас успешный upper transition
виден в `2/3` comparable station-days (Aug11, Aug12), failed upper — `1/3`
(Aug4). Механизмы входа различаются: Aug11 — reached max36 +
`HEATING_CONTINUES`; Aug12 — persistent calibrated probability + price
dislocation до physical hit. Это не правило «всегда брать верхнюю».

Learning fingerprint:

- `case_id`: `shenzhen-2026-08-12-36c-persistent-value-reprice`
- `station_icao`: `ZGSZ`, settlement observation `45035 / Lau Fau Shan`
- `weather_regime`: late heating / central adjacent buckets / delayed exact receipt
- `information_trigger`: stable run-matched P36 plus ask collapse25→13¢
- `failure_layer`: source timing and multi-candidate signal selection
- `failure_mode`: correct central value captured; lower candidates remained open until exact receipt
- `opportunity_status`: captured and executable for $1
- `weather_edge`: yes, model-based
- `timing_edge`: yes
- `execution_edge`: yes for $1
- `evidence_grade`: confirmed paper / official outcome pending
- `repair_hypothesis`: retain central persistent-value reprice; add receipt-triggered invalidation and dedupe policy copies
- `repair_test_status`: `supported` for v5 entry mechanism; `weakened` for lower-bucket invalidation

## Проверка прежнего исправления

`PERSISTENT_VALUE_TOP2 v5` был развёрнут до события с prospective boundary
`2026-08-11T19:50:20Z`; entry12-Aug не является replay. Этот кейс поддерживает
ремонт: центральная вероятность победила дешёвый хвост и поймала transient
reprice.

Предложенная после Aug11 low-latency HKO/invalidation проверка закрыта лишь
частично. Exact collector правильно сохранил identity `45035 / Lau Fau Shan`,
но first-seen36 пришёл через 95 минут после observation clock и через 30 минут
после ошибочного entry35. Поэтому `repair_test_status=weakened`: identity
правильная, latency/invalidation ещё не защищают lower-bucket entry вовремя.

Сохраняем safeguards: exact identity, local date/unit, no future receipt,
same-generation probability+book, two-sided fill, min size, fee и depth.

## Следующий честный тест

Не менять entry thresholds по одному победителю. Для следующих 20
`PERSISTENT_VALUE_TOP2` entry groups:

1. Считать уникальные station/date/token groups, а не пять policy-копий.
2. Сравнить TP25/TP50/TP90/split/HOLD на одинаковом entry group, включая
   official settlement, капитал и missing marks.
3. Отдельно публиковать результат top1 и top2: успех36 не должен скрывать
   проигрыш35.
4. В shadow добавить точный low-latency receipt для `45035` и измерить lag
   observation→receipt; после нового exact max немедленно invalidировать lower
   exact buckets.
5. Success metric: положительный total after-cost PnL без крупнейшей сделки и
   не хуже disciplined no-trade; rollback/stop — отрицательный результат или
   рост source-conflict entries.

## Статус

`captured and executable / official outcome pending / v5 mechanism supported /
source-latency invalidation weakened`.
