# Мюнхен / EDDM — 2026-08-18, доказанный TP на YES 19°C и заблокированный финальный YES 20°C

## Что проверяем

**Утверждение:** Polymeteo заранее увидел переход `18→19°C`, исполнимо вошёл
в `YES 19°C` ниже `10¢` и реализовал paper TP до дальнейшего перехода к
финальному лидеру `20°C`.

**Вердикт: PROVEN для движения 18→19 и realized paper TP; PARTIAL для
финального YES20; official settlement pending.** Это не официальный PnL и не
доказательство, что система заранее выбрала окончательную корзину дня.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Полный скрин, SHA256 `f21bdf1b3b6f76b9bfd87890498e07fda2682c510d92cdcff10f588803110da7` | UI: 20°C 99.8%; поздний рост 20°C к 100%, 21°C кратко рос и упал | Observed / high для UI |
| station max jump cohort, EDDM | causal max18 в06:12Z, max19 в07:32Z, max20 в07:52Z | Corroborated / high |
| station jump lifecycle position `7eb166…` | YES19 entry ask9.7¢, 10.3093 shares, total cost $1.04515 | Corroborated / high |
| тот же lifecycle | полный causal bid exit24.6¢; realized paper TP `+$1.39532247` после fees | Corroborated / high |
| jump receipts | YES20 был виден как +2 по33¢, затем exact-next по24¢, но остался observation-only | Corroborated / high |
| unified lifecycle receipt `d1a01…` | импорт старой YES19 позиции отклонён: отсутствуют clean authority/interval/generation поля | Corroborated / high |
| official state | финальный settlement passport ещё отсутствует | NO_EVIDENCE / pending |

Скрин сохранён `2026-08-18T20:43:07+03:00`. Станция EDDM, timezone
`Europe/Berlin`; timezone и точные cursor timestamps графика неизвестны.

## Хронология

| UTC | Что было известно | Рынок | Что сделала система |
|---|---|---|---|
| 06:12:09 | settlement-authorized max18°C | YES19 bid8.3¢ / ask9.7¢ | exact-next PAPER_ENTRY, 10.3093 shares |
| 06:14:04 | причинный стакан сохранён | стоимость с fee $1.04515 | позиция открыта до достижения19°C |
| 07:32:05 | станция впервые показала max19°C | последующий causal bid YES19 24.6¢ | цель достигнута; TP-проверка |
| 07:34–08:01 | max19 известен системе | полный bid fill доказан | CLOSED_TP25_AFTER_CAUSAL_HIT, `+$1.3953` |
| 07:34:18 | после max19 | YES20 bid20¢ / ask24¢ | observation-only: старый $1/minimum-order и price-cap path |
| 07:52:03 | станция показала max20°C | YES21 bid38¢ / ask42¢ | observation-only; финальный 20°C уже достигнут |
| 20:43 local capture | рынок почти определился | UI20 99.8%, UI21 <1% | скрин-контроль; official pending |

## Что взяли и что не взяли

- `YES19`: **взяли причинно и исполнимо** до station hit. Реализованный paper
  TP после modelled fees: `+$1.39532247`.
- `YES20`: будущий финальный лидер **был замечен**, сначала как `+2` по33¢,
  затем как exact-next по24¢, но старый фиксированный `$1` не набирал minimum
  5 shares и lifecycle не создал позицию. При 24¢ minimum principal был около
  `$1.20` до fee. Это поддерживает уже сделанный adaptive-minimum repair, но
  данный исторический кейс его не тестирует.
- `YES21`: краткий рост на графике не равен доказанной сделке. В causal snapshot
  корзина была дорогой, финально проиграла; timestamped profitable exit для неё
  не доказан.

## Почему график перевернулся

Наиболее сильное объяснение — последовательные station jumps `18→19→20°C`,
после которых рынок переносил вероятность вверх. Дополнительно движение могло
усиливаться исчезновением ликвидности прежних лидеров. Один UI-график не
доказывает точный момент доступного bid/ask, поэтому позднюю вертикальную линию
не считаем отдельной сделкой.

## Где архитектурный хвост

Старая station-jump линия честно открыла и закрыла YES19, однако unified owner
зарегистрировал соответствующий receipt как `REJECTED`: в импортированном
envelope пусты `authority_receipt` и `bucket_interval_c`, отсутствуют
`capture_generation_id`/`book_hash`. Поэтому торговый результат существует в
старом lifecycle, но не проходит в единый canonical lifecycle. Это дефект
передачи identity/authority, а не дефект самой сделки.

## Сравнение с 17 августа

- 17 Aug: дешёвый будущий YES27 оставался `+3` до sparse jump и был пропущен;
  ранняя причинная селекция финальной корзины была только PARTIAL.
- 18 Aug: обычный exact-next YES19 был выбран и дал доказанный TP; финальный
  YES20 наблюдался, но старый sizing path его заблокировал.

На двух последовательных Munich control-days имеем один selector miss и один
доказанный movement capture. Этого недостаточно для вывода о стабильной
прибыльности.

## Проверка прежних ремонтов

- causal weather timing, book/depth и paper TP: **supported**;
- adaptive minimum sizing: **not_tested**, потому что входы были до activation
  boundary ремонта;
- generic target replacement / unified lifecycle bridge: **weakened** — старая
  позиция не прошла canonical authority envelope;
- новый +2/orchestrator слой: **not_tested**, activation boundary была позже
  ранних мюнхенских jumps.

## Следующий честный тест

Не менять формулу по одному Мюнхену. В forward-only receipts проверять один
мост: каждый доказанный legacy entry обязан передавать в unified lifecycle
неизменяемые `station/date/event/token/bucket interval`, authority receipt,
generation id и exact book hash. Adaptive minimum разрешать только уже
выбранной причинной корзине, а не любой дешёвой.

## Learning fingerprint

- `case_id`: `munich-2026-08-18-proven-19c-tp-blocked-final-20c`
- `station_icao`: `EDDM`
- `failure_layer`: unified lifecycle identity bridge / legacy sizing
- `failure_mode`: profitable exact-next TP exists outside canonical owner; final reached winner was observation-only under old minimum sizing
- `weather_edge`: proven for18→19; partial for final20 selection
- `timing_edge`: proven for YES19
- `execution_edge`: proven for YES19; partial/counterfactual for YES20
- `opportunity_status`: realized paper movement win; official result pending
- `repair_hypothesis`: canonical authority-envelope bridge plus already-frozen adaptive minimum
- `repair_test_status`: forward_pending

## Статус

`PROVEN realized paper TP / PARTIAL final-winner capture / official pending / no live order`.
