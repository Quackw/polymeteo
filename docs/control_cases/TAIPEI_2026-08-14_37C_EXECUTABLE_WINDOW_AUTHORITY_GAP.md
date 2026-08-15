# Тайбэй — 2026-08-14 — исполнимое окно 37°C при пробеле settlement-authority

## Что проверяем

Claim: `Frozen cycle4 могла законно и реалистично купить YES37 не дороже 18¢
после settlement-authorized подтверждения RCSS36 и до переоценки рынка.`

Verdict: **UNPROVEN**, confidence high для ограничения доказательства. Само
исполнение YES37 по 15–18¢ доказано, а поверхность модели в этот момент давала
`P37≈40.18%`. Но paired settlement-authorized receipt для RCSS36 отсутствует:
authority capture той же генерации имеет `NO_EVIDENCE`. Поэтому это не
доказанная пропущенная сделка защищённой модели и не основание ослаблять guard.

Коротко: рынок дал реальное окно на финальный displayed leader, система видела
направление, но не имела права превратить operational-only температуру в paper
entry. Реальный cycle4-вход был в достигнутые 35°C и закончился отрицательно.

## Доказательства

- Screenshot 1: `2026-08-14T10:52:37Z`, 1428×678, SHA256
  `166299e84ca06a609ef565ebf3e49227d58c948d5c65e63079d7ec22e963a781`.
  Видно `37°C 100.0%` и поздний вертикальный переход после двух откатов.
- Screenshot 2: `2026-08-14T10:52:52Z`, 1440×840, SHA256
  `0035ea4f4da0280ea352d3a27d27c0e11c266d04b4c8e4c111866bccaed8ad6f`.
  Видно, как 36°C держались примерно 35–50%, кратко поднимались к 65–85% и
  затем упали к нулю. Exact cursor clocks на обоих скринах отсутствуют.
- Retained ladder archive, RCSS 2026-08-14: timestamped bid/ask, depth,
  `$1 VWAP`, minimum order and generation identity.
- Strategy evaluation archive: causal running max, probability surface,
  candidate, signal family and rejection reasons.
- Source-authority history: capture `e0be1e2c-...` at `03:52:18Z` —
  `NO_EVIDENCE`, blocker `operational_only_source_controls_probability_surface`.
- Strategy journal records a GREEN state for the earlier YES35 entry while a
  separate authority-history capture later labels that generation
  `FUTURE_PENDING`. This conflict is preserved, not silently reconciled.

Evidence grade: `partial/corroborated`. Execution and model state are
corroborated; official settlement and the missing authorized receipt remain
pending.

## Что происходило

Все station-local времена ниже — `Asia/Taipei (UTC+8)`.

| UTC / Taipei | Что было известно тогда | Рынок | Действие Polymeteo | Класс |
|---|---|---|---|---|
| 03:30 / 11:30 | authoritative pairing ещё не доказан | YES37 bid16 / ask20; `$1=5 shares`, min5 met | ранний context отвергнут: candidate changed / retry expired / timing not causal | corroborated, high |
| 03:35 / 11:35 | max35, `P35=14.18%`; стратегия хранит GREEN | YES35 ask0.7¢; YES36 ask76¢; YES37 ask51¢ | `PRICE_RECHECK_REACHED` купил paper YES35 | corroborated, high; authority conflict retained |
| 03:50 / 11:50 | operational max36; `P36=23.51%`, `P37=40.18%`, `P≥38=36.31%`; paired authority отсутствует | YES37 bid14 / ask18; `$1=5.56 shares`, min5 met; deep ask book | candidate router выбрал ≥38, затем rejected retry/timing; YES37 entry отсутствует | corroborated, high |
| 03:55–04:00 / 11:55–12:00 | та же operational-only стадия | YES37 ask15–15.18¢; `$1≈6.6 shares`, min5 met | paper YES37 не открыт | corroborated, high |
| 04:05 / 12:05 | позднее подтверждение ещё не используется задним числом | YES37 bid85 / ask88; `$1` уже ниже min5 | дешёвое окно закрыто | corroborated, high |
| 04:15 / 12:15 | operational max37; authority `NO_EVIDENCE` | YES37 bid93 / ask95; затем около99.8 без ask | новые positive entries запрещены | corroborated, high |
| 10:52 / 18:52 | post-event screenshot | 37°C displayed100%; 36°C <1% | только forensic review | observed, high |

Невидимый путь цены между snapshots не интерполируется.

## Альтернативные объяснения

1. **Реакция рынка на продвижение max35→36→37** — strongest. Синхронное
   движение соседних корзин и causal source progression согласуются по времени.
2. **Receipt/generation pairing lag** — strongest explanation no-entry. Рынок
   был исполним, но settlement authority не подтверждала operational36.
3. **Тонкая книга или одиночная сделка** — частично могла усилить whipsaw, но
   повторные snapshots и большая depth у YES37 против версии про один случайный
   print.
4. **Stale/cropped chart** — не позволяет датировать линии по скриншоту, но не
   отменяет серверные book clocks.

## Три преимущества

- Weather edge: **unknown/partial**. Frozen surface ставила YES37 выше ask18,
  но управлялась operational-only max36. Без settlement-authorized receipt это
  не доказанная законная погодная edge.
- Timing edge: **partial**. Нужная вероятность и дешёвая книга совпали в
  11:50–12:00, но разрешающий settlement clock не совпал.
- Execution edge: **yes**. В 11:50 ask18, spread4¢, `$1` полностью исполнялся
  на 5.56 shares при minimum5; окно повторялось до 12:00.

## Что взяли и упустили

- YES35: **captured and executable** в cycle4 по 0.7777¢; latest/max proven
  paper exit PnL около `-$0.92745`. Это важный контрпример: дешёвая достигнутая
  корзина не обязана выигрывать, пока режим `HEATING_CONTINUES/UNCERTAIN`.
- YES36: **seen and correctly filtered / hindsight-only as entry**. Когда max35
  был causal, ask был 76¢ при `P36≈32.43%`; после max36 ask был около86¢ при
  `P36≈23.51%`, а `$1` не выполнял minimum size. Скриншотный ранний график не
  доказывает доступный вход при нужной погодной информации.
- YES37: **captured direction, protected entry not authorized**. Исполнение
  доказано, paper position отсутствует, причина — authority plus candidate
  routing/timing. Нельзя называть это realized или official profit.
- YES≥38: legacy entry был открыт до cycle4 и имел transient paper TP. Это не
  точность финальной корзины, не результат cycle4 и не складывается с YES35.
- Official settlement: `pending`. Displayed100% не подменяет официальный исход.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `taipei-2026-08-14-37c-executable-window-authority-gap`
- `station_icao`: `RCSS`
- `market_date`: `2026-08-14`
- `weather_regime`: `heating_continues / intraday max advance`
- `information_trigger`: `operational source max35→36→37; settlement receipt missing`
- `failure_layer`: `timing + source authority + candidate routing`
- `failure_mode`: `minimum-order winner book existed before an authorized paired receipt`
- `opportunity_status`: `captured direction; correctly quarantined; entry indeterminate`
- `weather_edge`: `unknown`; `timing_edge`: `partial`; `execution_edge`: `yes`
- `evidence_grade`: `partial/corroborated`
- `repair_hypothesis`: `same-generation settlement-receipt/book pairing in a frozen shadow line`
- `repair_test_status`: `forward_pending`

Closest mechanisms: Wuhan Aug13 reached26 upper-surface bias, Shanghai Aug13
late reached29 receiver, Singapore Aug14 32→33 authority gap, and the Aug14
mature Asia cohort. In a narrowly defined three-case receipt-timing cohort
(Taipei, Wuhan, Shanghai), authority/book clocks fail to align in `3/3`; only
Taipei has a proven cheap minimum-order-compliant eventual-leader book before
repricing (`1/3`). Это повторяемый authority-clock риск, но новый по силе
execution proof.

## Проверка прежнего исправления

`PRICE_RECHECK_REACHED` действительно открыл YES35, но финальный displayed
leader стал 37°C. Поэтому кейс **weakens** идею использовать reached bucket как
самостоятельное правило победителя в продолжающемся нагреве; он не отменяет
receiver как краткосрочную TP-линию.

Settlement-authority safeguard **supported** и должен остаться: без него
operational-only сигнал был бы принят как settlement truth. Reached-vs-next
calibration остаётся `forward_pending`; формула текущего цикла не менялась.

## Следующий честный тест

- Отдельная frozen shadow-линия, activation boundary после 2026-08-14.
- На каждом max advance сохранять одной generation identity: authorized receipt,
  operational receipt, P(reached/next/upper), bid/ask, depth, `$1 VWAP`, min5,
  spread, fees и decision reason.
- Основная метрика: official after-cost PnL на независимых закрытиях; рядом —
  capture rate финальной корзины и transient TP25/50/90, но без суммирования.
- Success: больше authority-safe executable leader captures без роста
  source-conflict entries и с улучшением result без крупнейшей сделки.
- Stop: любой operational-only entry, ухудшение official after-cost результата
  или winner-concentration, скрывающая отрицательный результат без top winner.

## Статус

`partial/corroborated`; official pending. Live trading, orders, risk, Telegram
и стратегия не менялись.
