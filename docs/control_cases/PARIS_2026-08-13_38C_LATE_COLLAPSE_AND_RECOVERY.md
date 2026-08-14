# Париж / LFPB — 2026-08-13, поздний обвал YES 38°C и возврат к 99¢

Paper/shadow forensic only. Этот разбор не разрешает live-торговлю и не меняет
формулу по одному победителю.

## Проверяемое утверждение и вердикт

**Утверждение:** поздний откат YES 38°C примерно с 90¢ до 32¢ был реальным
исполнимым повторным входом, который Polymeteo мог причинно распознать до
возврата рынка к 99¢.

**Вердикт: PARTIAL.** Исполнимый откат **PROVEN**: в `14:45 UTC` точная книга
LFPB/13-Aug/YES38 имела bid/ask `28/32¢`, spread `4¢`, bid-depth около
`$110.5`, ask-depth около `$961.5`. Через двадцать минут книга уже была
`96/99¢`. Но причинный сигнал на покупку 38°C в дешёвом окне
**CONTRADICTED**: settlement-authorized и operational max оставались `37°C`,
а run-matched exact-bucket probability 38°C была только `2.1495%`.

Переход станции `37→38°C` fast-source увидел в `15:04:05 UTC`; атомарный
event был захвачен в `15:07:56`, а quote в `15:08:07` уже стоил `96/99¢`.
Следовательно, система видела сам дешёвый стакан, но физическое подтверждение
правильной корзины пришло после закрытия дешёвого окна. Скрин показывает 38°C
около 98%, но официальный settlement пока не доказан.

## Источники и градация доказательств

| Источник | Что подтверждает | Grade |
|---|---|---|
| Screenshot SHA256 `1ed0339a…` | 38°C около98%, поздний V-shaped rollback | observed / high для UI, без fill proof |
| `temperature_ladder_books/books_2026-08-13.jsonl` | двухсторонние книги, depth, min order, run-matched probability | corroborated / high |
| `station_max_jump_atomic_v1/requests.jsonl` | exact LFPB jump `37→38°C`, observed/capture clock | corroborated / high |
| `station_max_jump_forward_cohort_v1/observations_2026-08-13.jsonl` | первая post-jump current-38 quote `96/99¢`; no $1 entry | corroborated / high |
| `weather_reprice_strategy_lab_v1/latest.json` | фактический paper-entry был YES37, не YES38 | corroborated / high |
| Polymarket official closeout | ещё отсутствует | unknown |

## Причинная временная линия

Время ниже UTC / Europe/Paris (`UTC+2`). Точный timezone шкалы графика и
cursor-time неизвестны, поэтому исполнимость привязана к серверным книгам.

| UTC / Paris | Погода, известная тогда | Исполнимый рынок YES38 | Действие |
|---|---|---|---|
| 13:25 / 15:25 | running max37 | `90/94¢` | рынок почти уверен в 38 |
| 14:15 / 16:15 | max37; exact P38 `1.91%` | `63/64¢` | цена начинает ломаться |
| 14:25 / 16:25 | max37; P38 `2.1495%`; settlement receipt уже старше freshness-limit | `34/40¢` | strict proof для 38 отсутствует |
| **14:45 / 16:45** | max37; источник observed14:34; receipt `NO_EVIDENCE` по свежести | **`28/32¢`, spread4¢, глубокая ask book** | данные видны, но paper YES38 не открыт |
| 14:55 / 16:55 | max всё ещё37 | `40/50¢` | рынок начинает возврат |
| 15:05 / 17:05 | consumer всё ещё видит max37 | `96/99¢` | дешёвое окно уже закрыто |
| **15:04 observed; 15:07:56 captured** | fast WU фиксирует exact jump `37→38°C` | 15:08:07 current38 `96/99¢` | jump-cohort observation-only; `$1<5 shares` |
| 15:10+ / 17:10+ | operational max38 | `97/99¢` | причинно правильный вход слишком дорог |
| screenshot 15:30 / 17:30 | market open / formal closeout pending | UI около98% | не официальный результат |

## Исполнимость и размер

- При ask32¢ `$1` покупает только `3.125` shares, а exchange minimum равен
  `5`. Поэтому «вход на доллар» был бы отклонён.
- Минимальный реальный paper-order: `5 × 32¢ = $1.60`; taker fee по текущему
  контракту `$0.05440`; total `$1.65440`.
- Counterfactual sale 5 shares по исполнимому bid96¢ после exit fee `$0.00960`
  дал бы `+$3.13600` after both fees. Это **hindsight market PnL**, не результат
  стратегии и не официальный settlement.
- Depth на 32¢ был достаточным для minimum order; этот rollback нельзя списать
  на один микролот. Но больший размер требует отдельного depth replay.

## Что система реально взяла

Polymeteo не открывал YES38. В `13:05:43 UTC` experimental
`PERSISTENT_VALUE_TOP2` открыл YES37 по average ask15¢:

- TP25/TP50 закрылись в `14:16:05` по bid29¢: `+$0.822203` каждый как
  policy mirrors;
- TP90 закрылся в `14:26:04` по bid57¢: `+$2.675800`;
- это одна physical entry group и результаты политик выхода нельзя складывать;
- HOLD37 не является выигрышем settlement, потому что displayed winner сейчас
  38°C, а официальный исход ещё pending.

Таким образом, система торгово использовала соседнюю 37°C во время падения,
но не распознала дешёвый eventual winner38 до возврата.

## Почему такой откат возник

Прямую причину сделки рынка доказать нельзя. Наиболее совместимая с данными
реконструкция:

1. До 15:04 станция и наши causal receipts подтверждали только 37°C, а модель
   считала 38°C маловероятной. Падение 38 было содержательно объяснимо, а не
   очевидной ошибкой рынка.
2. Книга была настоящей двухсторонней и глубокой, поэтому версия «графический
   глюк / один принт» ослаблена.
3. После нового print38 рынок вернулся к99 раньше, чем пятиминутная цепочка
   успела сформировать дешёвый post-jump order. Это информационная гонка, а не
   сломанный collector.
4. Forecast/model update, внешний источник или крупный участник могли начать
   возврат раньше нашего fast receipt; точного causative market order нет.

## Сравнение с похожими PSF-кейсами

Это не первый whipsaw, но один из самых сильных book-confirmed rollback именно
будущей winning bucket:

- Istanbul 13-Aug: reached27 + cooling были доказаны до дешёвого входа; winner
  пойман. Это положительный causal control.
- Singapore 12-Aug: reached32 был доказан и куплен по7.4¢; source conflict
  породил лишний YES33. Это evidence-coherence control.
- Paris 13-Aug: YES38 был дешёв и исполним, но 38 ещё не был достигнут и модель
  давала лишь2.15%. Это counterexample против правила «покупай каждый V-drop».

В узкой reviewed whipsaw-когорте `3` station-day большие движения были
реальными, но только `2/3` имели causal reached/weather support в дешёвом
окне. Поэтому chart-shape сам по себе не является стратегией.

## Decision audit

### Что сработало

- exact station/date/unit/token: LFPB, 13-Aug, Celsius38;
- collector сохранил rollback каждые пять минут и доказал depth;
- jump path увидел `37→38` с observed/captured clock;
- min-order guard честно не превратил `$1` в невозможный fill;
- никаких real orders, live/risk/Telegram actions не было.

### Что остаётся пробелом

- price-only collapse не создаёт отдельную same-time re-evaluation строку для
  next-degree; данные есть, но decision audit менее явный;
- settlement receipt в дешёвом окне был stale по строгому freshness limit;
- переход fast-source→atomic занял 3m51s, а first quote после jump уже99¢;
- модель могла недооценивать late +1°C, но этот один winner не отличает
  calibration bias от правильного ex-ante отказа.

## Следующий честный paper-тест

Добавить не production-правило, а forward shadow cohort
`NEXT_DEGREE_WHIPSAW_RECEIVER_V1`:

1. Триггер — падение exact next-degree ask минимум на40pp от recent high в
   двух последовательных книгах; не ждать нового station jump.
2. Отдельно сохранять `settlement authority`, current max, phase, remaining
   heat, exact run-matched probability, min5/depth и source age.
3. Две неизменяемые линии: `no-trade` и minimum-order entry. Stale/substituted
   settlement source остаётся observation-only, не считается доказанной
   сделкой.
4. Набрать минимум20 независимых station-day и official closeouts. Promotion
   только при положительном after-cost aggregate **без крупнейшего winner** и
   без source/identity violations.
5. Stop/rollback: shape-only entries дают отрицательный official result или
   guard пропускает подменённую/несвежую settlement station.

## Learning fingerprint

- `case_id`: `paris-2026-08-13-38c-late-collapse-and-recovery`
- `weather_regime`: late heating tail, running max37→38
- `information_trigger`: market collapse before fast-source degree advance
- `market_behavior`: executable V-drop 94→32¢, rebound to bid96/ask99¢ in ~40m
- `failure_layer`: forecast/timing race plus missing price-only decision row
- `opportunity_status`: executable hindsight opportunity; causal entry absent
- `weather_edge`: absent at cheap window; proven only after repricing
- `timing_edge`: market led causal receipt
- `execution_edge`: present for minimum five-share order
- `evidence_grade`: market process confirmed; official outcome pending
- `repair_hypothesis`: forward next-degree whipsaw cohort, not threshold change
