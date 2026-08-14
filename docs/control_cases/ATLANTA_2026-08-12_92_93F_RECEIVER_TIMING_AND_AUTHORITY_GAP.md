# Атланта / KATL — 2026-08-12, победивший receiver 92–93°F

## Что проверяем

**Claim under test:** могла ли Polymeteo причинно и исполнимо купить победивший
`YES 92–93°F` до вертикального движения к 100%.

**Вердикт: PARTIAL.** Реальный bounded paper-вход доказан в `20:20Z`: exact
KATL, settlement-authorized maximum `91°F`, модельная вероятность следующей
корзины `49.6492%`, двухсторонняя книга `32/39¢`, минимальные `5` акций и
положительный after-cost expected PnL. Вход не состоялся только из-за
`receiver_timing_direction_not_proven`.

Лучшее видимое окно около `15¢` в `20:30Z` тоже было полностью исполнимым, но
в этот момент settlement-authority receipt отсутствовал. Поэтому нельзя
задним числом утверждать, что система честно могла купить именно по `15¢`.

## Контракт и официальный исход

- Город/станция: Atlanta / KATL.
- Дата рынка: `2026-08-12`.
- Нативная единица: °F.
- Победившая корзина: `92–93°F`.
- Frozen официальный максимум: `92°F` (`33.3333°C`).
- Daily summary отдельно сообщает `93°F`; это расхождение сохранено, но обе
  величины попадают в одну и ту же корзину `92–93°F`, поэтому winner не меняется.
- First frozen 92°F observation: `20:52Z` / `16:52 America/New_York`.
- Скрин: рынок завершён, `92–93°F = 100%`.

## Доказательства

| Источник | Что доказывает | Уверенность |
|---|---|---|
| Screenshot SHA256 `6c7f44e7...a0a9c44a` | победитель и форма поздней волатильности | medium: нет cursor-time и стакана |
| `official_weather_closeouts/latest.json` | exact KATL/date/unit, frozen max92°F, first max observation | high |
| `temperature_ladder_books/books_2026-08-12.jsonl` | 240 exact-token книг YES92; bid/ask, depth, VWAP, minimum order | high |
| `station_max_jump_forward_cohort_v1/observations_2026-08-12.jsonl` | система видела YES92, но оставляла observation-only | high |
| `weather_architecture_repair_shadow_v1/observations_2026-08-12.jsonl` | exact authority/economics/gate на 20:20 и authority gap на 20:30 | high |
| `weather_reprice_strategy_lab_v1/state.json` | лаборатория покупала 86/88/90/98, но не победивший YES92 | high |

## Причинная временная шкала

Atlanta local = UTC−4.

| UTC / local | Доступная информация | YES92 book | Решение |
|---|---|---|---|
| 15:19 / 11:19 | max81°F | около 51/56¢ | phase-terminal YES92 observation-only |
| 17:58 / 13:58 | max90°F, прогрев продолжается | около 54¢ ask | YES92 observation-only |
| 19:28 / 15:28 | max91°F | 65/70¢ | higher-step YES92 observation-only; lab вместо него открыл дешёвый YES94 |
| **20:20 / 16:20** | **settlement-authorized max91°F; P(92–93)=49.6492%** | **32/39¢; min5 adaptive fill proven** | **expected after-cost PnL +$0.47298, но timing gate отклонил** |
| **20:30 / 16:30** | authority receipt временно отсутствует | **9/15¢; $1 fully filled** | цена прекрасная, но weather authority NO_EVIDENCE |
| 20:52 / 16:52 | station series впервые печатает92°F | рынок уже близок к резкой переоценке | причинное погодное подтверждение winner |
| 20:55 / 16:55 | максимум уже достигнут | 95/96¢ | дешёвое окно закрыто |
| 21:08 / 17:08 | jump observer получает max92 | YES92 ask98¢ | открывает NO92 и hotter 94/96; YES92 поздно |
| 22:10 / 18:10 | итог практически ясен | 99.8/99.9¢ | движение завершено |

## Исполнимость и деньги

Доказанный причинный bounded counterfactual в `20:20Z`:

- 5 shares × 39¢ = `$1.95` principal;
- entry fee = `$0.05948`;
- total cost = `$2.00948`;
- официальный gross payout = `$5`;
- hypothetical official HOLD PnL = **`+$2.99052`**.

Это не фактическая прибыль. Фактического position/fill receipt нет. Fixed `$1`
при 39¢ дал бы лишь 2.56 shares и нарушил minimum5, поэтому адаптивный размер
был обязателен.

В `20:30Z` ask/VWAP `15¢` и `$1` fill были исполнимыми, но источник был
`NO_EVIDENCE`. Этот минимум цены остаётся диагностикой потери receipt-liveness,
а не разрешённым входом.

## Что система взяла и что упустила

- **Не взяла:** победивший YES92 ни в одной лабораторной линии.
- **Взяла:** более дешёвые YES86/88/90/98; часть 88/90 давала TP-движения, но
  официальная HOLD-логика проиграла, потому что winner оказался92–93.
- **После достижения92:** открыла NO92 и верхние YES94/96 — направление
  allocation оказалось противоположным официальному результату.
- **Правильно сохранила:** minimum-order и settlement-authority запреты; их
  нельзя отключать.
- **Упустила архитектурно:** отдельный adaptive reached/next receiver, который
  мог пройти на 39¢ без требования лишнего timing-подтверждения.

## Альтернативные объяснения

| Объяснение | За | Против | Ранг |
|---|---|---|---|
| Timing gate был слишком строг для settlement-authorized next receiver | все остальные доказательства и положительная экономика были PROVEN | до фактических92 оставался риск остановки на91 или overshoot | 1 |
| Settlement receipt liveness потеряла лучший 15¢ момент | authority GREEN в20:20, NO_EVIDENCE в20:25–20:55 | 39¢ окно всё равно было доступно раньше | 2 |
| Fixed `$1` sizing мешал правильной корзине | 2.56 shares < min5 | bounded 5-share adaptive fill был доказан | 3 |
| Модель не видела92 | не поддерживается | P92=49.65%, exact token и книги сохранены | 4 |
| Подмена станции или °C/°F | не поддерживается | KATL/date/F exact; 92/93 disagreement не меняет bucket | 5 |

## Три преимущества

| Edge | Есть? | Где сломалось |
|---|---|---|
| Weather | **yes в 20:20** | max91 и вероятность next bucket были settlement-authorized |
| Timing | **partial** | направление было разумным, но отдельный gate требовал недоступное подтверждение |
| Execution | **yes для adaptive 5 shares; no для fixed $1** | книга/глубина/fee доказаны; нужен bounded stake `$2.01` |

## Связь с прошлыми случаями

В узкой hand-reviewed когорте `Toronto29`, `Helsinki18`, `Warsaw22`,
`Atlanta92` правильная центральная/достигнутая корзина была видна, но не стала
фактической позицией в **4/4** случаях. Причины различаются:

- Toronto: minimum-order + отсутствие adaptive receiver recheck;
- Helsinki: stop-probability/timing подтвердились после переоценки;
- Warsaw: operational/settlement source conflict;
- Atlanta: adaptive economics и authority были доказаны на39¢, но timing gate
  всё равно заблокировал; на15¢ уже исчез authority receipt.

Идентичный Atlanta-механизм `positive adaptive EV + authority PROVEN + only
timing reject` пока подтверждён лишь в **1/4**, поэтому формулу по одному кейсу
не меняем. Но общий receiver/source/timing failure layer повторяется 4/4 и
требует отдельного forward-контура.

## Проверка прежнего ремонта

- Jump capture: **supported** — все ступени81→92 и exact-token books сохранены.
- Adaptive minimum sizing: **supported** в repair observer на39¢.
- Settlement-authority guard: **supported** — честно запретил15¢ при receipt gap.
- Receiver decision: **failed by logic** — при полностью доказанных данных на39¢
  единственным blocker был timing-direction gate.
- PSF integrity v4: **not tested by this case** — Atlanta Aug12 произошла до
  deployment v4 Aug13; использовать её как forward-успех нельзя.

## Следующий честный тест

1. `SETTLEMENT_AUTHORIZED_NEXT_RECEIVER_V1`, только paper/shadow.
2. Условия: exact station/date/unit/generation; authorized max ровно на одну
   ступень ниже target; target probability положительна after all costs;
   adaptive min5 cost не выше `$3`; свежая two-sided книга.
3. Timing не удаляется, а переводится из абсолютного запрета в отдельную
   сравниваемую линию: `strict_timing` против `authorized_next_receiver`.
4. При потере receipt кандидат немедленно остаётся observation-only, даже если
   цена падает до15¢.
5. Собирать минимум20 независимых station-days; метрики: official after-cost
   PnL, результат без крупнейшего winner, drawdown, receipt-gap rate,
   receiver-vs-upper allocation и доля false early receivers.

## Learning fingerprint

- `case_id`: `atlanta-2026-08-12-92-93f-receiver-timing-authority-gap`
- `station_icao`: `KATL`
- `weather_regime`: late-afternoon heating into exact upper receiver
- `information_trigger`: settlement-authorized max91°F with P92=49.65%
- `failure_layer`: timing gate + source receipt liveness + minimum sizing
- `failure_mode`: positive adaptive receiver rejected by timing; later best price occurred during authority gap
- `opportunity_status`: missed by logic at39¢; not authorized at15¢
- `weather_edge`: yes at39¢
- `timing_edge`: partial
- `execution_edge`: yes with adaptive 5 shares
- `evidence_grade`: confirmed for outcome/books/source/gate; partial for screenshot-only visual timing
- `repair_hypothesis`: bounded settlement-authorized next receiver as a separate forward line
- `repair_test_status`: `forward_pending_v4`

Live/orders/risk/Telegram не менялись.
