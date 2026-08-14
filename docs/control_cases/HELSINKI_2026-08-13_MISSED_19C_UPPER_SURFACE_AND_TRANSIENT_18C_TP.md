# Хельсинки / EFHK — 2026-08-13, пропущенная 19°C и верхнее смещение surface

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо взял `YES 19°C` до позднего
вертикального движения рынка.

**Вердикт: CONTRADICTED.** В лабораторном state нет позиции `YES19`. Вместо
неё были открыты `YES22`, `YES21`, `YES18` и поздний `YES20`. `YES18`
действительно дал исполнимые TP25/50/90, но это был transient reprice
проигравшей корзины, а не захват отображаемого победителя 19°C.

Отдельное утверждение, что 19°C уже официальный победитель, пока **UNPROVEN**:
скрин показывает `19°C 99.0%`, а official closeout server68 ещё имеет статус
`station_day_registered_closeout_not_due`. Реальных ордеров не было.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-8dae9759-ba54-4139-9b63-263ffc2a8797.png`, SHA256 `bc04eb48…` | 19°C отображается 99%; 20°C долго лидировал около 30–70%, 21°C держался около 15–30%, затем обе верхние корзины обнулились | Observed / high для UI, не для fill/settlement |
| Метаданные PNG | Снимок создан `2026-08-13T15:34:00Z` (`18:34 Europe/Helsinki`) | Observed / high |
| server68 `outputs/weather_reprice_strategy_lab_v1/latest.json` | Позиции были только по 22/21/18/20; exact19 отсутствует | Corroborated / high |
| server68 laboratory execution records | $1 fills, min-order, fee и executable TP по 18°C доказаны; верхние 22/21/20 имеют последние доказанные marks около полного убытка | Corroborated / high |
| server68 source-authority receipt внутри позднего 20°C entry | `authorized_max_c=19`, `operational_max_c=19`, GREEN; несмотря на это surface дала P20=35.29% и открыла20 по5¢ | Corroborated / high |
| server68 official closeout | Official result ещё не наступил | Corroborated / high |

Точный часовой пояс оси Polymarket и cursor-times скачков неизвестны. Поэтому
график не используется как trade-by-trade книга.

## Временная линия

Станция `EFHK`, `Europe/Helsinki` (UTC+3), Celsius, exact-degree buckets.

| UTC / Хельсинки | Что было известно | Действие / книга | Вывод |
|---|---|---|---|
| 12 Aug 06:05 / 09:05 | EARLY_RUN_MATCHED P22=16.81% | `YES22`, avg ask4¢, total `$1.048`, 25 shares | Ранний upper-tail value bet; последний proven mark −$1.02425 |
| 13 Aug 06:25 / 09:25 | PERSISTENT_VALUE_TOP2 P21=30.62% | `YES21`, avg ask16¢, total `$1.042`, 6.25 shares | Верхняя корзина; последний proven mark −$1.03012 |
| 07:20 / 10:20 | HEATING_MOMENTUM и REMAINING_HEAT_BUDGET делят один physical entry | `YES18`, avg ask3.386¢, total `$1.04831`, 29.531 shares | Один token/trigger, не две независимые сделки |
| 10:25–10:30 / 13:25–13:30 | 18°C кратко переоценился | TP25/50 около avg7.003¢: `+$0.92348`; TP90 avg7.482¢: `+$1.05896` | Исполнимый timing profit на проигравшей корзине |
| 13:55 / 16:55 | Authority уже GREEN: exact station/day max19 | RUN_CONSENSUS_PERSISTENCE P20=35.29%; `YES20` avg ask5¢, total `$1.0475` | Ключевой архитектурный промах: surface осталась на +1°C выше достигнутого max |
| 15:34 / 18:34 | Скрин | 19°C=99%, 20/21≈0 | Exact19 системой не взят |
| 15:41 / 18:41 | Сохранённый bid20 | avg bid0.2¢, mark `−$1.0095` | Поздний upper entry быстро подтвердился как плохой |

## Что взяли и что упустили

- Exact `YES19` **упущен**: бумажной позиции нет.
- `YES18` взят и выгодно закрыт по TP. Это реальная paper-прибыль одной
  альтернативной exit-policy, но не weather hit и не official settlement.
- HEATING_MOMENTUM и REMAINING_HEAT_BUDGET по18 используют один token,
  trigger, цену и время; их нельзя складывать как две независимые прибыли.
- `YES22`, `YES21` и `YES20` — три отдельные верхние экспозиции одного
  station-day. Их последние доказанные $1 marks примерно `−$1.02425`,
  `−$1.03012`, `−$1.0095` соответственно.
- Exact book-entry для 19°C в этом разборе не доказан. График показывает
  рыночное окно, но без сохранённой ask-ladder нельзя заявлять
  counterfactual fill.

Классификация: `displayed winner missed / transient losing-bucket TP captured /
upper probability surface bias repeated / official pending`.

## Три преимущества

| Преимущество | Статус | Почему |
|---|---|---|
| Weather edge | **no для выбранных верхних buckets; exact19 unproven** | Authority уже знала max19, но surface продолжила предпочитать20/21/22 |
| Timing edge | **yes только для 18°C TP** | Реальный bid позволил выйти прибыльно до обнуления18 |
| Execution edge | **yes для зафиксированных $1 entries/exits** | Ask/bid ladder, minimum order и fee сохранены; hypothetical19 fill не доказан |

## Связь с предыдущим Хельсинки

Ближайший контроль —
[`HELSINKI_2026-08-11_REACHED_18C_MARKET_OVERSHOOT_19C.md`](HELSINKI_2026-08-11_REACHED_18C_MARKET_OVERSHOOT_19C.md).
11 августа система не взяла уже достигнутую18°C, потому что surface держала
основную массу на19/20. 13 августа правильная отображаемая корзина стала19°C,
но система снова распределила деньги вокруг неё и выше — 20/21/22 — и не
открыла exact19.

Для двух рассмотренных EFHK station-days:

- displayed exact bucket captured: `0/2`;
- repeated upper-surface displacement: `2/2`;
- profitable transient reprice на проигравшей корзине: `1/2`.

Это ещё малая выборка, но повтор механизма сильнее объяснения «случайный один
скрин». Нельзя ослаблять settlement-authority: она сработала правильно. Ошибка
лежит после неё — в выборе корзины и portfolio coherence.

## Learning fingerprint

- `case_id`: `helsinki-2026-08-13-missed-19c-upper-surface-transient-18c-tp`
- `station_icao`: `EFHK`
- `market_date`: `2026-08-13`
- `weather_regime`: cool maritime heating / reached19 / late market confirmation
- `information_trigger`: settlement-authorized max19 plus persistent upper surface
- `failure_layer`: probability calibration and portfolio selection
- `failure_mode`: reached exact bucket omitted while +1/+2/+3C and lower transient buckets receive entries
- `opportunity_status`: displayed winner missed; exact fill opportunity unproven
- `weather_edge`: no for selected upper buckets
- `timing_edge`: yes for transient18 reprice only
- `execution_edge`: yes for recorded $1 paper entries/exits
- `evidence_grade`: partial (execution proven, official pending)
- `repair_hypothesis`: `SETTLEMENT_ANCHORED_REACHED_BUCKET_PRIORITY_AND_STATION_DAY_NETTING_V1`
- `repair_test_status`: `supported_by_2_of_2_helsinki_controls_forward_pending`

## Следующий честный тест

Shadow-only, без live и без ослабления authority:

1. Когда settlement-authorized max достигнут и GREEN, всегда создавать
   counterfactual exact reached bucket рядом с next-degree и upper tail.
2. Одновременно считать один netted station-day portfolio: reached, +1°C,
   +2°C и lower transient; не складывать labels/exit policies.
3. Для reached bucket требовать отдельную executable ask-ladder, min-order,
   fees и after-cost edge; отсутствие книги остаётся `NO_EVIDENCE`, не сделкой.
4. Запрещать новому upper entry после подтверждённого max, если run-matched
   calibration не показывает достаточную вероятность ещё одного градуса.
5. На 20 независимых official station-days сравнить reached-vs-next official
   PnL, TP/HOLD, capital-at-risk и результат без крупнейшего winner.
6. Stop condition: reached-priority cohort не улучшает net official PnL либо
   прибыль существует только за счёт transient TP проигравших buckets.

## Статус

`partial / exact19 not captured / upper-surface bias repeated / executable18
TP proven / official closeout pending / repair forward-only`.
