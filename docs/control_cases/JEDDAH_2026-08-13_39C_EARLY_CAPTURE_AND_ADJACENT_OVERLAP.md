# Джидда / OEJN — 2026-08-13, ранний захват 39°C и соседнее дублирование

## Что проверяем

**Утверждение:** Polymeteo реально мог и фактически успел открыть paper `YES
39°C` до позднего вертикального движения рынка.

**Вердикт: PROVEN.** Это не вывод только по графику. В лабораторном журнале
есть два причинных момента покупки exact-token `YES 39°C`: `2026-08-12
06:05:45Z` по средней ask `7¢` и `2026-08-13 06:25:38Z` по `11.1111¢`.
Оба $1-входа были полностью исполнимы по сохранённой лестнице и включают
5-процентную fee-модель. Затем по тому же токену появились реальные bid,
достаточные для TP, а поздний bid достиг `99.9¢`.

Отдельное утверждение, что официальный победитель уже 39°C, пока
**UNPROVEN**: скрин показывает `39°C 99.8%`, но официальный closeout на момент
разбора отсутствует. Реальных ордеров не было.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-7440abf6-2998-4a58-a792-5c721b128719.png`, SHA256 `e2312df7…` | 39°C отображается 99.8%; раньше ≥41°C долго лидировал около 50–75%, а 39°C был заметно дешевле | Observed / high для UI, не для fill/settlement |
| Метаданные PNG | Снимок создан `2026-08-13T15:32:50Z`, то есть `18:32:50 Asia/Riyadh` | Observed / high |
| server68 `outputs/weather_reprice_strategy_lab_v1/latest.json` | EARLY_RUN_MATCHED купил39 по7¢; MODEL_REVISION и PERSISTENT_VALUE_TOP2 используют один более поздний trigger по11.1111¢ | Corroborated / high |
| server68 temperature ladder / marks | $1 fill, min-order, fee, поздние executable bids и TP | Corroborated / high |
| server68 source-authority audit | operational/fast max39, но settlement proof оставался stale с max38; новая monetary permission была запрещена | Corroborated / high |
| server68 official closeout | Official result отсутствует | Corroborated / high |

Часовой пояс шкалы графика Polymarket и точные cursor-times скачков неизвестны.
Поэтому форма графика используется только как наблюдаемое движение, а не как
trade-by-trade история.

## Что происходило

Станция `OEJN`, `Asia/Riyadh` (UTC+3), Celsius, exact-degree buckets.

| UTC / Джидда | Что было известно тогда | Книга/действие | Вывод |
|---|---|---|---|
| 12 Aug 06:05 / 09:05 | EARLY_RUN_MATCHED P(39)=8.5796% | avg ask7¢, total cost `$1.0465`, около14.286 shares | Первый ранний causal capture39 |
| 13 Aug 06:25 / 09:25 | MODEL_REVISION/PERSISTENT_VALUE P(39)=25.9795% | avg ask11.1111¢, total cost `$1.04444`, 9 shares | Второй causal entry moment; две labels делят один trigger и не являются двумя независимыми идеями |
| 10:25 / 13:25 | Рынок ещё не завершил reprice | early-lot TP90 по avg bid14.56¢, `+$0.94464` | Малый ранний выход был исполним |
| 10:35–10:46 / 13:35–13:46 | Bid39 укреплялся | поздний lot TP25/50/90: avg15.694/20.778/23¢; `+$0.30852/+0.75149/+0.94586` | Выходы доказаны стаканом, но их нельзя складывать между exit-политиками |
| около11:15 / 14:15 | operational max39, settlement receipt всё ещё max38 и stale | source authority `NO_EVIDENCE`, new money=false | Fail-closed защита не позволила притвориться, что settlement39 уже доказан |
| 15:32 / 18:32 | Скрин | UI39=99.8% | Рыночное подтверждение пришло значительно позже entries |
| около16:21 / 19:21 | Сохранённый bid39 | bid/avg99.9¢; early HOLD `+$13.22422`, later HOLD `+$7.94611` | Исполнимый mark, но не official realized PnL |

## Альтернативные объяснения

1. **Рынок поздно получил подтверждение 39°C или эквивалентный быстрый
   источник.** Наиболее вероятно; точный внешний feed не установлен.
2. **Графический провал перед вертикалью был тонким стаканом или UI
   агрегацией.** Возможен. Он не нужен для доказательства раннего входа:
   entries и последующие bids сохранены независимо.
3. **39°C ещё может не быть официальным settlement winner.** Возможно до
   closeout; поэтому HOLD остаётся mark, а не официальной прибылью.
4. **Успех был случайным tail-shot.** Ослабляется тем, что same-day entry имел
   P39≈25.98% против avg ask≈11.11%, но один день не доказывает стабильную
   стратегию.

## Три преимущества

| Преимущество | Статус | Почему |
|---|---|---|
| Weather edge | **partial/provisional** | Обе замороженные вероятности были выше executable ask; официальный исход и settlement-adjacent proof ещё pending |
| Timing edge | **yes** | Входы сделаны до вертикального reprice и до позднего рыночного подтверждения |
| Execution edge | **yes для $1 paper** | Полные ask-ladders, min-order и fee учтены; несколько последующих bid-exits доказаны |

## Что взяли и упустили

- Exact `YES39` **взят**, paper execution доказан.
- EARLY и same-day lots — два разных момента вложения. Но MODEL_REVISION и
  PERSISTENT_VALUE_TOP2 внутри второго момента используют один trigger; их
  нельзя считать независимыми стратегическими победами.
- TP25/50/90/HOLD — альтернативные выходы одного lot, их PnL не складывается.
- Одновременно лаборатория открывала ошибочные соседние корзины:
  `YES40` примерно по20¢ (последний доказанный mark около `-$1.03525` на lot),
  `YES37` около0.9¢ (около `-$0.94399`) и дешёвый `YES36`.
- `YES38 HEATING_MOMENTUM` дал выгодный TP50 на движении, но это не
  доказательство правильного official bucket.
- Следовательно, главный результат — не «вся система выиграла», а
  **правильная 39°C была поймана; портфельная шея всё ещё открывала соседние
  противоречивые экспозиции**.

Классификация: `captured and executable / official outcome pending / adjacent
portfolio overlap present`.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `jeddah-2026-08-13-39c-early-capture-adjacent-overlap`
- `station_icao`: `OEJN`
- `market_date`: `2026-08-13`
- `weather_regime`: desert heating / late exact-degree confirmation
- `information_trigger`: early run-matched value, then model revision
- `failure_layer`: none for exact39; portfolio coherence for adjacent buckets
- `failure_mode`: correct modal/reached bucket captured while legacy families also buy neighboring degrees
- `opportunity_status`: captured and executable
- `weather_edge`: provisional yes
- `timing_edge`: yes
- `execution_edge`: yes for $1 paper
- `evidence_grade`: partial (execution confirmed, official pending)
- `repair_hypothesis`: `SAME_STATION_DAY_EXPOSURE_NETTING_AND_MODAL_PRIORITY_V1`
- `repair_test_status`: `supported_for_capture_ambiguous_for_attribution`

Ближайший контроль —
[`JEDDAH_2026-08-11_MODAL_PRICE_DISLOCATION_40C.md`](JEDDAH_2026-08-11_MODAL_PRICE_DISLOCATION_40C.md).
Там правильная отображаемая40 была сохранена по11¢, но пропущена из-за
отсутствия price-only emitter. В двух рассмотренных джиддинских dislocation/
late-degree днях правильный displayed bucket был причинно исполнителен в
`2/2`, но реально captured только в `1/2` — 13 августа. Это поддерживает
механизм persistent modal/value recheck, но не позволяет приписать весь успех
одному repair: exact family attribution различается.

Корректная защита, которую нельзя убирать: stale settlement receipt обязан
блокировать новые строгие деньги, даже если уже существующий ранний lot
выглядит прибыльным.

## Проверка прежнего исправления

- Run-matched/value lines теперь поймали exact39 до reprice — ожидаемое
  направление улучшилось относительно 11 августа.
- Book, fee и min-order доказали исполнимость, а не midpoint-фантазию.
- Source-authority guard сработал fail-closed после расхождения operational39
  и stale settlement38.
- Однако прежний ремонт **не решил physical-exposure dedupe**: несколько
  labels и соседних buckets продолжают создавать иллюзию множества
  независимых ставок.

Вердикт repair-test: `supported` для capture-механизма, `forward_pending` для
портфельного netting; не `fixed`.

## Следующий честный тест

Shadow-only `SAME_STATION_DAY_EXPOSURE_NETTING_AND_MODAL_PRIORITY_V1`:

1. Группировать все labels по `station+date+token`; один trigger — одна
   физическая возможность и одна строка результата.
2. При открытом modal/reached bucket показывать соседние entries как
   overlays/counterfactuals, а не независимую прибыль.
3. Не запрещать соседнюю ступень автоматически: измерять её только при новом
   причинном source/model revision и после full after-cost edge.
4. Сохранять settlement-authority fail-closed для новых денег.
5. Набрать минимум20 независимых station-days; сравнить official HOLD,
   TP25/50/90, capital-at-risk, результат без крупнейшего winner и число
   противоположных/соседних exposures.
6. Stop condition: netted cohort отрицателен либо улучшение исчезает без
   крупнейшей сделки.

Это наблюдательный ремонт отчёта/когорты, не разрешение live и не изменение
порогов по одному скрину.

## Статус

`partial / exact 39°C paper capture and executable exits proven / displayed
winner only / official pending / adjacent exposure coherence unresolved`.
