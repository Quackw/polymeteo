# Варшава / EPWA — 2026-08-18, adaptive TP на 19°C и сохранённый финальный YES 21°C

## Что проверяем

**Claim under test:** могла ли Polymeteo причинно и исполнимо купить финальный
`YES 21°C` существенно раньше поздней вертикальной переоценки рынка.

**Вердикт: PROVEN для ранней причинной книги и paper observation `YES21`;
PARTIAL для полноценной lifecycle-сделки; official settlement pending.** При
settlement-authorized maximum `19°C` observer сохранил `YES21` как `+2` с
исполняемым `$1` VWAP `12.727273¢`. Но эта запись не стала канонической
позиционной цепочкой с TP. Отдельный adaptive-minimum receiver действительно
торговал `YES19` и доказал прибыльный TP.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Три скрина, SHA256 `6499b81e…`, `2d44fca0…`, `355c43ca…` | UI: 21°C 99.9%; 19/20°C финально ниже1%; обе нижние корзины раньше поднимались примерно к55–85% | Observed / high для UI |
| `station_max_jump_forward_cohort_v1/observations_2026-08-18.jsonl` | EPWA progression15→16→17→18→19→20→21 и причинные книги каждой ступени | Corroborated / high |
| тот же forward receipt, 10:08:05Z | YES21 bid7¢, ask12¢, `$1` VWAP12.727273¢, 7.857 shares, min5, `PAPER_ENTRY` | Corroborated / high |
| `adaptive_minimum_receiver_paper_v1/state.json` | YES19 entry5 shares по42¢, total cost$2.1609; authority GREEN, max18, probability50.9867% | Corroborated / high |
| тот же adaptive state | target19 reached; TP25 и TP50 alternative lanes закрылись по bid66¢, PnL `$1.083` каждая | Corroborated / high |
| station-jump transition lifecycle | отдельный старый YES17 entry5.833¢ достигнут, но поздний bid2¢ не дал TP; official pending | Corroborated / high |
| unified lifecycle | старый YES17 receipt REJECTED из-за пустого authority/identity envelope | Corroborated / high |
| official closeout | финальный settlement passport отсутствует | NO_EVIDENCE / pending |

Скрины сохранены `2026-08-18T17:44:39–17:45:12Z`. Станция EPWA,
timezone `Europe/Warsaw` (UTC+2 в эту дату); timezone и cursor timestamps
Polymarket-графика неизвестны.

## Что происходило

| UTC / Warsaw local | Что было известно | Рынок | Действие Polymeteo |
|---|---|---|---|
| 08:13 / 10:13 | max15→16, ещё далеко до median peak | YES17 VWAP5.833¢; YES18 20¢ | broad observer сохранил current/+1/+2 paper observations |
| 08:34 / 10:34 | max16→17 | YES18 ask19¢; YES19 ask43¢ | +1 YES18 paper; YES19 old `$1` minimum block |
| 09:04 / 11:04 | max17→18 | YES19 ask45¢; YES20 ask45¢ | old observer only; `$1` не набирает min5 |
| 09:30–09:32 / 11:30 | authority GREEN, max18; exact-next19 probability50.99% | YES19 exact-minimum5 shares по42¢ | adaptive-minimum position FILLED, cost$2.1609 |
| 10:04–10:08 / 12:04 | max18→19 | YES21 bid7¢ / best ask12¢ / `$1` VWAP12.727¢ | `JUMP_PLUS_2_YES PAPER_ENTRY` observation; не canonical position |
| 10:13 / 12:13 | authorized target19 reached | YES19 later reprices | adaptive target marked reached |
| 11:35 / 13:35 | max ещё ниже финального21 | YES19 causal bid66¢ | TP25 and TP50 alternative scenarios each close with `+$1.083` |
| 12:33–12:39 / 14:33 | max19→20 | YES21 bid4¢ / `$1` VWAP14.151¢ | exact-next YES21 paper observation saved, still not promoted |
| 12:53–12:56 / 14:53 | max20→21 | YES21 bid14¢ / ask18¢ | current YES21 paper observation; adaptive old19 invalidated later |
| 17:44–17:45 capture | late market state | UI21 99.9%;19/20 below1% | screenshot control; official pending |

## Альтернативные объяснения

1. **Рынок отреагировал на последовательные EPWA jumps.** Самое сильное:
   причинно сохранённая цепочка `18→19→20→21` совпадает с переносом лидера.
2. **Thin-book/settlement-finalization усилили позднюю вертикаль.** Возможно:
   скрин не содержит cursor time и полного позднего стакана.
3. **Источник или округление могли изменить финальную корзину.** Пока нельзя
   исключить полностью: официальный daily closeout не финализирован. Однако
   identity EPWA и nearest-integer interval в runtime согласованы.

## Три преимущества

| Edge | Есть? | Доказательство | Где разрыв |
|---|---|---|---|
| Weather | **yes / partial** | settlement-authorized19 и causal +2 candidate21 до дальнейших jumps | observer не доказывает terminal probability final21 |
| Timing | **yes** | YES21 сохранён в10:08Z, до max20 и max21 | поздний UI move без cursor времени |
| Execution | **yes at entry** | two-sided book, 7.857 shares >= min5, fees/cost сохранены | канонический exit/TP для YES21 отсутствует |

## Что взяли и упустили

- `YES19 adaptive minimum`: **captured and executable**. Пять shares по42¢,
  total cost `$2.1609`; доказанный выход по66¢ даёт `+$1.083`.
- TP25 и TP50 — **альтернативные политики одной и той же позиции**. Их нельзя
  складывать в `$2.166` и нельзя складывать с другими Warsaw strategies.
- `YES21`: **captured and executable as a broad paper observation**, но не
  превращён в canonical lifecycle position. Это не realized PnL.
- `YES17` в старом lifecycle: target достигнут, но цена уже упала; TP не
  состоялся. Открытый official hold отделён от adaptive YES19.
- `YES20`: поднимался на графике, но финально проиграл; отдельной прибыли по
  скрину не считаем.

## Decision audit

Adaptive-minimum процесс был разумным и впервые на свежем forward-кейсе
устранил прежний ложный отказ `$1 < 5 shares`: корзина выбиралась по погодному
сигналу и authority GREEN, а не потому, что стоила дёшево. Safeguards
identity/authority/cost cap сохранились.

После достижения и последующего инвалидирования19°C процесс остановился:
station-day уже имел adaptive opportunity, а generic replacement для EPWA не
существует. HKO replacement repair сюда намеренно не применяется, потому что
он заморожен только для HKO official-live authority.

## Связь с прошлыми случаями

- **Istanbul 18 Aug:** старые 28/29 targets заняли station-day; причинный
  replacement YES31 был исполнителен, но не открыт.
- **Hong Kong 18 Aug:** тот же invalidated-target mechanism, но исправление
  сделано только для HKO и не может молча распространяться на WU cities.
- **Munich 18 Aug:** движение YES19 взято, финальный YES20 observation-only;
  canonical authority bridge неполон.
- **Warsaw 12 Aug:** source-authority conflict; это важный контрпример. Новый
  Warsaw18 adaptive entry имеет `GREEN`, `source_conflict=false`, поэтому
  старый guard ослаблять нельзя.

Репозиторий подтверждает как минимум четыре named invalidation/ownership cases
(HKO, Istanbul, Munich, Warsaw), но полный denominator всех просмотренных
station-days не восстановлен. Поэтому повторяемость: **4 matching cases /
unknown denominator**, а не процент.

## Проверка прежнего исправления

- `adaptive minimum receiver paper v1`, activation17-Aug11:45Z:
  **supported forward** — первый доказанный EPWA вход прошёл exact minimum и
  дал executable TP.
- HKO replacement: **cannot_test** — другой station/source contract.
- generic replacement: **not deployed**; Warsaw усиливает гипотезу, но не
  разрешает менять формулу задним числом.
- unified lifecycle bridge: **weakened** для legacy YES17; missing authority,
  interval, generation и book hash снова привели к REJECTED import.

## Контрфакты

| Сценарий | Разрешённая информация | Результат | Валидность |
|---|---|---|---|
| Actual adaptive19 TP | max18 authority GREEN, exact book42¢ | `+$1.083` per alternative TP policy | PROVEN paper |
| Disciplined no trade | ничего не покупать | $0 | valid baseline |
| Early YES21 | max19, +2 paper receipt, VWAP12.727¢ | entry proven; exit/PnL pending | PARTIAL, без будущего winner knowledge |
| Купить21 только потому, что теперь 99.9% | использует будущий исход | красивый hindsight | invalid |

## Следующий честный тест

Отдельная frozen `GENERIC_INVALIDATED_TARGET_REPLACEMENT_SHADOW_V1` для WU
cities, не изменение adaptive cohort. После authority-proven invalidation:

1. освободить selection ownership, но не стереть старую позицию или её PnL;
2. повторно оценить только current/exact-next с fresh GREEN authority;
3. требовать causal HEATING_CONTINUES, exact identity/book и adaptive-minimum
   fill с cost cap `$5.25`;
4. дедуплицировать все legs как один station-day economic risk;
5. проверить минимум20 независимых closes; success — positive official PnL
   без крупнейшего winner и положительный realized TP отдельно; rollback —
   рост ложных upper-tail legs или authority conflict.

## Learning fingerprint

- `case_id`: `warsaw-2026-08-18-adaptive-19c-tp-captured-final-21c`
- `station_icao`: `EPWA`
- `market_date`: `2026-08-18`
- `claim_under_test`: executable YES21 was captured before late repricing
- `weather_regime`: sustained multi-step heating into expected peak window
- `information_trigger`: settlement-authorized station jumps18→19→20→21
- `failure_layer`: lifecycle ownership / target replacement
- `failure_mode`: final +2/exact-next candidate retained as paper observation but not promoted after lower adaptive leg
- `opportunity_status`: adaptive19 captured and TP; final21 captured observation, lifecycle incomplete
- `weather_edge`: yes/partial
- `timing_edge`: yes
- `execution_edge`: yes at entry
- `evidence_grade`: confirmed for receipts/TP; official pending
- `repair_hypothesis`: generic authority-scoped invalidated-target replacement
- `repair_test_status`: adaptive supported; generic replacement forward_pending

## Статус

`PROVEN adaptive realized paper TP / PROVEN early executable YES21 observation /
PARTIAL final lifecycle / official pending / no live order`.
