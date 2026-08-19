# Хельсинки 18 августа 2026 — финальная 20°C была выбрана заранее, но не получила lifecycle

## Что проверяем

**Claim:** Polymeteo причинно увидел будущую корзину `YES 20°C` до поздней
вертикальной переоценки, имел исполнимый стакан, но не создал каноническую
paper-позицию из-за старого фиксированного `$1` и неполной передачи между
observer и lifecycle.

**Вердикт: PROVEN для раннего выбора, timing и исполнения; PARTIAL для
финальной корзины до official settlement.** При settlement-authorized
максимуме `18°C` сохранены одновременно `HEATING_CONTINUES`, candidate `20°C`
и двусторонний стакан `51/52¢`. Adaptive-minimum арифметика позволяет купить
ровно пять shares за `$2.6624` с fee, но запись осталась `OBSERVATION_ONLY`.
Позже сохранён bid `95¢`, полностью покрывающий эти пять shares. UI показывает
`20°C 99.9%`, однако официальный settlement ещё ожидается.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Два скрина, SHA256 `ee9c20b1…`, `5c3c8130…` | UI: 20°C 99.9%; YES19 поздно поднимался примерно к80–85% и обнулился | Observed / high для UI |
| `station_max_jump_forward_cohort_v1/observations_2026-08-18.jsonl` | причинная EFHK progression14→15→16→17→18→19→20 и книги каждой ступени | Corroborated / high |
| receipt 08:29:29Z | при max18, `HEATING_CONTINUES`, YES20 bid51/ask52¢, ask-depth `$4845.90`, min5 | Corroborated / high |
| frozen `paper_execution_engine_v1` | exact minimum5 shares: principal `$2.60`, fee `$0.0624`, total `$2.6624`, внутри cap `$5.25` | Derived / high |
| receipt 09:59:05Z | при max19 YES20 bid43/ask46¢; exact minimum total `$2.3621` | Corroborated + derived / high |
| receipt 14:58:53Z | после достижения20 bid95¢, bid-depth `$470.8052`; выход пяти shares после всех costs даёт mark `+$2.075725` | Derived from causal books / high |
| adaptive/exact/generic lifecycle states | канонической EFHK18 opportunity нет; generic repair активирован только18:00:34Z, после кейса | Corroborated / high |
| official closeout | финальный settlement passport ещё отсутствует | NO_EVIDENCE / pending |

Скрины сохранены `2026-08-18T17:57:52Z` и `17:58:12Z`. Хельсинки в эту
дату UTC+3. Cursor timestamps самого графика неизвестны, поэтому график не
используется как доказательство fill.

## Что происходило

| UTC / Helsinki local | Что было известно | Рынок | Действие Polymeteo |
|---|---|---|---|
| 07:08 / 10:08 | max15→16, `HEATING_CONTINUES`, до peak ещё около238 минут | phase-terminal YES20 bid58/ask60¢ | правильная корзина сохранена, но `$1` не набрал min5; observation only |
| 08:27–08:29 / 11:27–11:29 | max17→18, `HEATING_CONTINUES`, before expected window | +2/terminal YES20 bid51/ask52¢ | повторный правильный candidate; adaptive five-share fill был возможен, position не создана |
| 09:57–09:59 / 12:57–12:59 | max18→19, expected peak window | exact-next YES20 bid43/ask46¢ | ещё одно исполнимое окно; снова observation only |
| 14:57–14:58 / 17:57–17:58 | max19→20, after expected window | YES20 bid95/ask98¢ | достигнутая корзина подтверждена; сохранён исполнимый выход, но продавать нечего |
| 17:57–17:58 capture | official closeout ещё pending | UI20 99.9%, UI19 ниже1% | screenshot control only |

## Альтернативные объяснения

1. **Рынок постепенно переоценивал продолжающийся нагрев EFHK.** Лучше всего
   согласуется с причинной progression и тремя сохранёнными книгами YES20.
2. **Поздняя вертикаль была settlement/finalization rotation.** Возможно для
   последнего участка, но не отменяет ранние executable 46–52¢ окна.
3. **20°C могла ещё проиграть по официальному источнику или rounding.** Пока
   нельзя исключить: UI99.9% не заменяет official settlement.

## Три преимущества

| Edge | Статус | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **yes / partial** | `HEATING_CONTINUES` и 20°C выбрана при max18, затем 20 достигнута | official final pending |
| Timing | **yes** | candidate и book сохранены примерно за6.5 часа до bid95¢ | точное время UI vertical неизвестно |
| Execution | **yes** | min5 по52¢ или46¢ полностью исполним; поздний bid95¢ покрывает lot | position фактически не была открыта |

## Что взяли и упустили

- `YES20`: **captured as causal observation, missed as canonical paper
  position**. Counterfactual executable mark для входа52¢ и выхода95¢ —
  `+$2.075725` после paper fees. Это не realized PnL.
- `YES19`: рынок дал transient движение примерно до80–85%, но финально UI
  обнулился. Его нельзя складывать с missed YES20 как независимую прибыль.
- Ранние дешёвые 15–18°C observation legs относятся к тому же EFHK station-day
  risk и не складываются с YES20.
- Realized paper TP: отсутствует. Open mark: отсутствует, потому что position
  не создана. Official settlement: pending. Live orders: не отправлялись.

## Связь с прошлыми случаями

- **Helsinki17:** broad +2 YES22 был реально открыт снизу, но не прикреплён к
  общему TP lifecycle — положительный контроль раннего выбора.
- **Warsaw18:** финальный YES21 сохранён как исполнимый +2 observation, но не
  стал canonical position после нижнего adaptive leg.
- **Munich18:** движение YES19 взято, финальный YES20 остался observation-only.
- **Istanbul18:** после инвалидирования старых targets не открылся актуальный
  YES31.

Повторяемый fingerprint — правильная следующая/terminal корзина присутствует
в causal observer, но теряется на границе sizing/ownership/lifecycle. Это как
минимум пять named station-days с разными activation boundaries; полный
denominator не восстановлен, поэтому процент не заявляется.

## Проверка прежних ремонтов

- Adaptive minimum receiver: **not consumed for this source receipt**. Его
  арифметика доказала исполнимость, но EFHK candidate не стал opportunity.
- Exact-next boundary layer: **cannot test early window** — activation
  `12:26:32Z`, после лучших 08:29 и09:59 книг.
- Generic reopen/consumption repair: **cannot test** — activation
  `18:00:34Z`, после всего кейса и скриншотов.
- Settlement safeguards: **supported** — UI winner не выдан за официальный.

## Следующий честный тест

Не менять формулу по одному Хельсинки и не backfill этот PnL. В уже запущенной
новой generic cohort проверять только post-boundary receipts:

1. один causal current/exact-next/terminal candidate получает immutable
   authority, identity и book envelope;
2. если `$1` не набирает min5, shared execution engine пробует ровно min5
   внутри cap `$5.25`;
3. accepted candidate обязан получить один canonical owner и TP25/50/90/HOLD;
4. observer legs дедуплицируются по station/date/token;
5. success: минимум20 независимых closes, ноль orphan accepted candidates,
   положительный after-cost result без крупнейшего winner;
6. rollback: identity conflict, duplicate capital или рост проигрывающих
   terminal/+2 tails.

## Learning fingerprint

- `case_id`: `helsinki-2026-08-18-final-20c-minimum-handoff`
- `station_icao`: `EFHK`
- `market_date`: `2026-08-18`
- `weather_regime`: sustained multi-step heating with late terminal rotation
- `information_trigger`: authorized max18 plus HEATING_CONTINUES
- `failure_layer`: sizing handoff / lifecycle ownership
- `failure_mode`: valid terminal/+2 candidate blocked by fixed-$1 minimum and not consumed by adaptive canonical owner
- `opportunity_status`: causal and executable observation; canonical position missed
- `weather_edge`: yes/partial
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for receipts and executable mark; official pending
- `repair_hypothesis`: shared adaptive sizing plus single-owner generic consumption
- `repair_test_status`: historical case cannot test post-boundary repair; forward_pending

## Статус

`PROVEN causal candidate / PROVEN executable entry and exit / NO actual paper
position / NO realized PnL / official pending / no live order`.
