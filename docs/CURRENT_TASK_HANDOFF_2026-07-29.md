# Polymeteo: актуальная передача задачи

## Дополнение 2026-08-22: literal EARLY_FORECAST_VALUE economic freeze v1

- Исправлена узкая owner-boundary дыра: буквальный `EARLY_FORECAST_VALUE`
  теперь observation-only и не может создавать новую legacy paper position.
- Производные ранние линии и `REHEAT_REVERSAL_YES` остаются экономически
  выключенными; все погодные и рыночные receipts сохраняются.
- Existing positions сохранены closeout-only. Production canary: active `137`,
  closed `479`, cash `$16.66647806`, realized `$19.96064811`, new actions `0`,
  disabled early cards `94`; IDs и бухгалтерия совпали с backup.
- Boundary:
  `server68-early-forecast-literal-freeze-v1-20260822T110040Z`; natural gate
  пока `0/2` независимых station-day после boundary.
- Proof:
  `docs/EARLY_FORECAST_LITERAL_ECONOMIC_FREEZE_V1_DALE_PROOF_2026-08-22.md`.

## Дополнение 2026-08-21: Kuala Lumpur REHEAT economic freeze v1

- `REHEAT_REVERSAL_YES` теперь observation-only экономически: новые позиции не
  создаются, fast/strict reached context, target token и causal book остаются
  видимыми.
- Existing positions closeout-only; natural Server68 cycle: active `108`,
  closed `463`, cash `$29.45596478`, realized paper PnL `-$2.60676522`,
  `new_actions=0`, disabled REHEAT candidates `80`.
- Boundary `server68-kuala-lumpur-reheat-economic-freeze-v1-20260821T130321Z`;
  full suite `5908 passed, 29 skipped, 180 subtests`.
- Общий canonical identity audit имеет отдельный старый хвост `389/411`;
  не смешивать его с доказанным узким REHEAT repair.
- Proof:
  `docs/KUALA_LUMPUR_REHEAT_ECONOMIC_FREEZE_V1_DALE_PROOF_2026-08-21.md`.

## Дополнение 2026-08-21: Seoul early economic freeze v1

- Повторяющийся Seoul-класс разделён правильно: оперативный RKSI/reached
  источник не менялся; исправлено только экономическое право ранних
  производных линий.
- `EXPERIMENTAL_PRE_HIT_NEXT_YES` и `PRE_HIT_NEXT_BUCKET_NO` теперь сохраняют
  полную карточку и причинный стакан, но получают видимую причину
  `early_forecast_value_economic_entry_disabled` и не создают новую paper
  position.
- Старые позиции сохранены closeout-only. Первый естественный production cycle:
  active `108`, closed `463`, cash `$29.45596478`, realized paper PnL
  `-$2.60676522`, new actions `0`, early disabled `2`.
- Server68 boundary:
  `server68-seoul-early-economic-freeze-v1-20260821T124211Z`; backup:
  `/opt/weather-hunt/backups/seoul-early-economic-freeze-v1-20260821T124211Z`.
- Runtime identity `397/397 PROVEN`. Full suite:
  `5906 passed, 29 skipped, 180 subtests passed`.
- Погодная модель, exact-next, поздний `POST_PEAK_UPPER_NO`, sizing, owner,
  replacement, TP, FULL_CONTROL/SIMPLIFIED_SHADOW и PnL accounting не
  менялись. Live/orders/risk/Telegram остались выключенными.
- Технический freeze доказан; торговая эффективность остаётся PARTIAL до
  первого нового естественного RKSI reached/exact-next и official outcome.
- Proof:
  `docs/SEOUL_EARLY_ECONOMIC_FREEZE_V1_DALE_PROOF_2026-08-21.md`.

## Дополнение 2026-08-21: Transition Trading V2 Stage 0 и contract v1

- Каноническое мастер-ТЗ 0–152 сохранено как
  `docs/POLYMETEO_TRANSITION_TRADING_V2_MASTER_SPEC.md`; SHA-256
  `ad152542...eaf7`.
- Stage 0 зафиксировал branch/HEAD/dirty/runtime baseline и полный recoverable
  snapshot без очистки пользовательского пакета. Подробности:
  `docs/TRANSITION_TRADING_V2_STAGE0_BASELINE_2026-08-21.md`.
- Созданы локальные disabled-by-default
  `core/transition_trading_v2_contract.py` и
  `config/transition_trading_v2.json`.
- `EARLY_FORECAST_VALUE` для новой cohort имеет только `OBSERVATION_ONLY` и не
  может создавать entry/owner/position. Legacy positions/PnL не менялись.
- Сам V2 также не имеет economic permission: activation timestamp отсутствует,
  server deployment не выполнялся.
- 15 targeted tests, py_compile, diff check и docs governance прошли.
- Соседний baseline: 150 passed / 8 известных отказов из-за отсутствующего
  legacy fixture `config/weather_reprice_selector_v2.json`; это не дефект V2.
- Полный proof:
  `docs/TRANSITION_TRADING_V2_CONTRACT_V1_DALE_PROOF_2026-08-21.md`.
- Следующий этап: causal reached→next dataset и leakage tests. До versioned и
  calibrated `P(next)` economic activation запрещена.

## Дополнение 2026-08-21: pre-day observer/storage readiness

- Повторный OOM `weather-causal-transaction-orchestrator-v1` устранён без
  повышения лимита памяти: перед циклом уплотняется только восстановимый
  `heating_epoch_store`; append-only heating journal не меняется.
- Cache 17 351→0, state 45 MB→1.7 MB. Временный canary и два production canary
  прошли; пики production 59.6/58.8 MB вместо достижения 192 MB. Ещё два
  естественных path-cycle завершились успешно.
- 224 opportunities, 0 pending и opportunities hash до/после совпали; модель,
  selector, owner и paper lifecycle не изменились.
- Runtime identity 396/396 `PROVEN`; topology `NO_EVIDENCE`, критических
  `BROKEN` больше нет. Старые OOM ещё видны в 24-часовом окне.
- Архиватор исправен: apply 0 candidates / 0 errors / 0 retryable. Диск около
  82%, свободно около 15 GB; warning относится к сегодняшним hot journals,
  которые намеренно сохранены до закрытия дня.
- Executor publish/pull свежий и `sync=ok`; minute state degraded только из-за
  partial HKO, stale/failed cities отсутствуют.
- Boundary:
  `server68-causal-orchestrator-cache-compaction-v1-20260821T0605Z`; backup:
  `/opt/weather-hunt/backups/causal-orchestrator-cache-compaction-v1-20260821T0605Z`.
- Tests: 90 passed. Live/orders/risk/Telegram не менялись.
- Полное доказательство:
  `docs/PRE_DAY_OBSERVER_AND_STORAGE_READINESS_DALE_PROOF_2026-08-21.md`.

## Дополнение 2026-08-21: квитанция целостности канонической замены

- Существующий retry замены не переписан: `WAITING_OWNER_REPLACEMENT` продолжает
  ждать свежий исполнимый exit book и повторяет проверку без нового фильтра.
- В single-owner lifecycle добавлена только read-only квитанция пары старой и
  новой корзин: stable attempt identity, token/book hash, generation, crossed
  book и causal clock. Она имеет `decision_influence=false` и
  `fail_open_for_paper_entry=true`.
- Два синтетических и два production canary прошли. Production state остался
  42 receipts / 18 positions / 18 accepted; решения и position identity не
  изменились. Естественной replacement-попытки после boundary пока не было.
- Server68 boundary:
  `server68-canonical-replacement-causal-integrity-v1-20260821T0443Z`; backup:
  `/opt/weather-hunt/backups/canonical-replacement-causal-integrity-v1-20260821T0448Z`.
- Runtime identity после синхронизации двух manifest: 394/394 `PROVEN`.
- Общий health остаётся честно `BROKEN` из-за старого timeout/OOM
  `weather-causal-transaction-orchestrator-v1`; deadman отдельно предупреждает
  о прогнозе роста дневных ladder journals. Это не вызвано новой квитанцией и
  не было скрыто либо ослаблено.
- Формула, exact-next, YES/NO, sizing, TP, cohort, live/orders/risk/Telegram не
  менялись. Полное доказательство и rollback:
  `docs/CANONICAL_REPLACEMENT_CAUSAL_INTEGRITY_V1_DALE_PROOF_2026-08-21.md`.

## Дополнение 2026-08-20: готовность канонического paper-контура к 21 августа

- Оперативный источник не отключался и не получил торговых полномочий. На
  server68 свежий atomic ladder содержит 1 738 строк без ошибок; station,
  temperature/maximum, source hash и причинный стакан продолжают сохраняться.
  На server174 WU collector активен, работает в `collector` safe mode; live,
  orders, risk и Telegram выключены.
- Исправлен lifecycle замены владельца: если честного свежего exit bid/depth
  пока нет, старая корзина получает видимый `WAITING_OWNER_REPLACEMENT` и
  проверяется повторно. Замена происходит только после появления исполнимого
  стакана и ровно один раз. Это не новый погодный или ценовой фильтр.
- Уменьшено давление hot-журнала: служебные изменения возраста/generation
  receipt больше не считаются новым рыночным событием; реальные изменения
  температуры, максимума, station/source identity и стакана сохраняются.
  Включён heartbeat через 72 цикла. Дневной файл всё ещё большой, потому что
  причинная погода хранится рядом с каждым token-book; дальнейшее разделение
  требует отдельного consumer/schema audit.
- Аналитический opportunity lifecycle больше не загружает 15 005 ненужных
  heating epochs: он получает компактную проекцию обязательных полей. Два
  естественных canary прошли при пике около 89 MB без swap.
- Canonical Event Ledger получает стабильные атомарные снимки трёх входов.
  Ложная ошибка `source state mutated` при конкурентном обновлении устранена;
  два canary дали `PROVEN`, 169 evidence, 42 owner decisions, 18 positions,
  без дубликатов и без блокировки paper-entry.
- Исправлена ложная runtime-тревога для конечной верхней корзины: если текущая
  корзина уже `≥N`, рынков `+1/+2` по контракту не существует. Health теперь
  отличает `market_bucket_not_listed` от потерянного causal book; обычная
  незавершённая лестница по-прежнему считается `BROKEN`. На естественном canary
  `EPWA|2026-08-20` invariant стал `PROVEN` без создания торгового действия.
- Старый отдельный `station-max-jump-forward-cohort-v1` временно остановлен на
  уровне path/timer: его 335 MB state вызывал timeout и swap, а downstream
  consumers у него не найдено. Atomic station-max evidence продолжает
  накапливаться; новые канонические позиции и operational source от него не
  зависят. Следующий отдельный ремонт — компактная state/settlement projection,
  catch-up и повторное включение.
- Runtime code identity server68: `PROVEN`. Основной healthcheck зелёный.
  Deadman оставляет честное предупреждение по диску: 87.7% сейчас и около 90%
  к следующей UTC-полуночи, ниже критического порога 92%. Архиватор включён и
  запланирован на `2026-08-21 00:10 UTC`; закрытые дневные journals должны быть
  сжаты и проверены.
- Узкие наборы тестов: 145 passed, 109 passed и 192 passed. Полный старый suite не объявлен
  зелёным: в dirty worktree уже известен не связанный с этим ремонтом baseline
  с отсутствующими runtime-config fixtures.
- Формула прогрева, remaining heat, exact-next selector, basket rules, owner
  semantics, sizing, TP25/50/90 и действующая forward cohort не менялись.
- Подробное доказательство и rollback:
  `docs/AUGUST_20_RUNTIME_READINESS_DALE_PROOF_2026-08-20.md`.

## Дополнение 2026-08-20: обязательный минимум 5 долей в operator portfolio

- Доказано, что экспериментальный `operator_paper_portfolio_v1` создавал
  бумажные позиции меньше биржевого минимума: на server68 остаются 38 таких
  старых открытых записей. Они не удалены и не переписаны.
- Контракт повышен до `operator_experimental_paper_contract_v3`: новая
  квитанция меньше 5 долей получает видимый
  `entry_minimum_shares_not_met` и не создаёт позицию.
- Это техническая проверка исполнения, не погодный/ценовой фильтр. Формула,
  selector, owner, TP и существующая когорта не менялись. Адаптивный размер
  остаётся отдельным будущим этапом; текущий путь честно отказывает.
- Server68 boundary: `2026-08-20T19:03:06+00:00`; backup:
  `/opt/weather-hunt/backups/operator-minimum-shares-v1-20260820T1900Z`.
- Два canary: success, 96 видимых minimum-size отказов, 0 новых действий,
  позиции 88/449 и cash `$18.92798922` не изменились.
- Полное доказательство:
  `docs/OPERATOR_MINIMUM_SHARES_V1_DALE_PROOF_2026-08-20.md`.
- Live, orders, risk и Telegram остались выключены.

## Дополнение 2026-08-20: расширенная история прогрева с 18 июля

- Старые `wu_fast_current_snapshots` подключены только как
  `HISTORICAL_DIAGNOSTIC`: 46 станций, 1 347 station-days, 10 707 ступеней.
- Evidence grade: A=777, B=398, C=172. Старый и атомарный архивы совпали по
  последнему operational maximum в 476/484 общих station-days (98.3%); это не
  официальный settlement score.
- Исправлено определение позднего прогрева: ночной интервал от полуночи до
  утра не считается плато; учитываются только две ступени внутри 08:00–20:00
  local. Предварительные завышенные доли superseded.
- Расширенный результат: WSSS 21/28 дневных повторных прогревов после ≥2ч,
  ZHHH 16/26, WMKK 16/27, ZBAA 14/26, OEJN 13/27.
- Builder: `scripts/build_city_heating_history_extended.py`; подробности:
  `docs/CITY_HEATING_HISTORY_EXTENDED_V1_2026-08-20.md`.
- Слой остаётся read-only и не меняет formula/selector/owner/sizing/TP.

## Дополнение 2026-08-20: архив времени прогрева городов v1

- Из read-only station-jump журналов за 9–20 августа построены профили всех
  доступных городов: 46 станций, 484 station-days и 3 555 уникальных новых
  максимумов.
- Добавлен воспроизводимый builder
  `scripts/build_city_heating_timing_archive.py`; его результат описывает
  локальное время ступеней, интервалы и позднее продолжение после плато ≥2ч.
- Самые частые дневные продолжения после ≥2ч в доступной строгой выборке:
  WSSS 10/11, OPKC и WMKK по 8/11, ZHHH 6/9. Ночной интервал от полуночи до
  утра исключён. Это контекст City Passport, не новый фильтр.
- Контракт строго read-only: `paper_only=true`, `shadow_only=true`,
  `decision_influence=false`; formula, exact-next, owner, sizing и TP не
  менялись.
- Подробности: `docs/CITY_HEATING_TIMING_ARCHIVE_V1_2026-08-20.md`.
- Targeted tests: 2 passed; control-case validator: 69 cases / 0 errors;
  registry tests: 2 passed. Runtime/server не переключались.

## Дополнение 2026-08-20: дальний прогрев v1 (локально, не активирован)

- Добавлен чистый read-only слой `core/far_heating_observation_v1.py`.
- Он сохраняет каждую дальнюю YES-корзину на расстоянии не менее +2°C вместе с
  причинной лестницей прогрева и стаканом того же поколения.
- Он не выбирает canonical bucket, не создаёт proposal/position/owner и имеет
  `decision_influence=false`, `fail_open_for_paper_entry=true`.
- Исторический пример Токио 30→33 остаётся `HISTORICAL_DIAGNOSTIC` и не является
  доказательством прибыли.
- Runtime/server не менялись; activation status — `NOT_ACTIVATED`.
- Контракт и дальнейший gate: `docs/FAR_HEATING_OBSERVATION_V1_2026-08-20.md`.
- Узкая проверка нового слоя и соседних контрактов: 153 passed.
- Полный suite текущего worktree не является зелёным baseline: 5643 passed,
  29 skipped, 126 failed из-за отсутствующих ранее ignored runtime-config JSON и
  зависящих от общего состояния старых тестов. Эти отказы не вызваны импортом
  нового слоя; runtime-подключение запрещено до чистой baseline-сверки.

## Дополнение 2026-08-03: единая бумажная бухгалтерия v1

Winner-only Telegram headline reconciled against frozen Polymarket
settlements and replaced by a canonical read-only master. Fresh server-68
truth: 482 Telegram signals, 456 executable entries, 434 closed, 36 wins / 398
losses, `-$1,585.250378`, with 22 executable entries still open/unpriced. The
full master currently has 830 versioned positions, 708 closed, 79 wins / 629
losses; cross-version PnL is explicitly non-additive. The clean-evidence layer
is 49 wins / 473 losses and `-$1,589.756086`.

Canonical files, proof policy, and canary acceptance are recorded in
`docs/PROJECT_PAPER_ACCOUNTING_V1_2026-08-03.md`. The isolated accounting
timer is enabled on server 68. Server 174 was compatibility-tested only from
`/tmp`. Live, Telegram, risk, orders, and the frozen v11 formula were not
changed. Full local verification: 4,507 passed, 21 skipped, 178 subtests
passed.

## Дополнение 2026-08-03: отдельная post-peak upper-NO v11

После провала v10 собрана новая, изолированная бумажная гипотеза. Она не
наследует денежный выбор v10: официальный максимум и время относительно пика
сначала выбирают +1 NO, затем синхронный стакан только проверяет исполнение.
Добавлены `core/post_peak_upper_no_v11.py`, отдельные builder/accountant/replay,
тесты и неустановленные systemd units. Все неполные случаи сохраняются как
наблюдения. Подробный контракт и границы приёмки находятся в
`docs/POST_PEAK_UPPER_NO_V11_IMPLEMENTATION_2026-08-03.md`. Live, Telegram,
risk и orders не менялись; прибыльность v11 ещё не доказана.

Canary установлен на сервере 68 отдельными таймерами. После трёх наблюдений:
3 поколения, 1 738 сохранённых строк на последнем снимке, 0 готовых денежных
кандидатов, 0 позиций и 0 несовпадений версии. На сервере 174 выполнена только
компиляция из `/tmp`; установленный исполнитель не менялся. Полный локальный
набор: 4 495 passed, 21 skipped, 178 subtests passed.

Дата проверки: 2026-07-29, часовой пояс оператора — Europe/Kiev.

## Источники правды

- канонический код на Mac: `/Users/mac/Projects/polymeteo`;
- рабочий погодный и бумажный сервер 68: `68.183.9.4:/opt/weather-hunt/new-chat`;
- сервер исполнителя 174: `174.138.0.113:/opt/polymeteo_executor`;
- неизменяемые контуры: live, Telegram, risk и orders.

По умолчанию разрешены только чтение, наблюдение, shadow и paper. Реальные
сделки не включены.

## Текущая архитектура

1. Основной погодный и рыночный контур: наблюдения, рынки, стаканы и бумажные
   решения.
2. Региональные и модельные сравнения: независимая проверка прогнозов.
3. WeatherBuck 2: вероятности текущей, +1 и +2 температурных корзин с реальными
   ask, bid, глубиной, спредом и расходами.
4. Погодная физика: прогрев, облачность, радиация, дождь, ветер, бриз,
   влажность, высотная атмосфера и другие наблюдаемые явления.
5. Авиационно-синоптическое обогащение: физическое объяснение продолжения или
   остановки прогрева. Пока не командует реальными действиями.
6. Слой времени: городские окна максимума, время погодного события, бумажного
   входа и первого движения рынка.

## Что подтверждено в этой проверке

- исполнитель снят с 68-го сервера и безопасно работает на 174-м;
- флаги реальных сделок и уведомлений исполнителя выключены;
- состояние исполнителя передаётся на 68-й через проверяемые поколения файлов;
- серверный код 68-го зафиксирован отдельным коммитом `02795643`;
- 162 серверных теста прошли;
- обычные журналы получили ротацию, исследовательские журналы не обрезаются;
- 1.62 ГБ старых расчётных журналов перенесены в проверяемый архив;
- LTAC отделён как необязательная отдельная модель: отсутствие её свежего
  файла не означает отказ обычных наблюдений Анкары.
- полный локальный прогон: 4 292 теста прошли, 21 ожидаемо пропущен,
  178 дополнительных проверок прошли;
- из 74 записей рабочих деревьев удалены только 3 недействительные записи;
  ни один существующий каталог не удалён.

## Честный текущий результат WeatherBuck 2

На 2026-07-29 основная бумажная механика выбора третьей, более горячей корзины
имеет 6 официальных закрытий, 0 побед и `-$6.25` после расходов. Это не отказ
сервера: все 6 входов имеют сохранённый стакан. На тех же случаях:

- первая по погодному рангу корзина: `-$1.49`;
- соседняя вторая корзина: `-$0.03`;
- скорректированная соседняя корзина: `-$0.02`;
- удержание выбранной третьей корзины: `-$6.25`;
- выход при достижении `+25%`: `-$2.31`;
- выход при достижении `+75%`: `-$3.72`.

На всех уже реализованных, включая ещё не закрытые официально случаи,
вариант `+75%` пока показывает `+$0.12`, но без крупнейшего победителя
остаётся `-$2.66`. Поэтому это ещё не доказанная прибыль. Новые фильтры не
добавлялись: все наблюдения сохраняются, а механики сравниваются параллельно.

## Что ещё требует новых результатов

- минимум 20 новых независимых официально закрытых бумажных случаев;
- сравнение вариантов выхода на одних и тех же входах;
- отдельный отчёт WeatherBuck 2 после расходов, без крупнейшего победителя;
- постепенное наполнение паспортов городов и временных окон.

## Безопасный порядок следующей задачи

Перед любым изменением модели обязательно применяется
[правило развития модели](MODEL_CHANGE_PROTOCOL.md): скриншот сначала становится
учебным случаем, затем новая гипотеза проверяется параллельно на всём наборе.
Одиночный удачный или неудачный график не является причиной менять правила.

1. Проверить состояния серверов 68 и 174, таймеры и свежесть источников.
2. Проверить отсутствие включённых реальных сделок.
3. Читать только новые уникальные бумажные случаи, не смешивая их со старой
   статистикой.
4. Показывать для каждого входа погоду, корзину, ask/bid, глубину, расходы и
   варианты выхода.
5. Не менять live, Telegram, risk и orders без прямого разрешения пользователя.

## Дополнение 2026-08-01: временной паспорт и 18 replay-кейсов

- Погодный сборщик теперь восстанавливает точный `observation_utc` из группы
  METAR `DDHHMMZ`, а также сохраняет offset-aware местное время снимка,
  местное время наблюдения и часовой пояс станции. Торговые пороги и решения
  не менялись.
- На production-снимке сервера 68 все 462 строки текущего локального дня
  получили местное время. Точный UTC наблюдения есть у 374; остальные 88
  относятся к четырём станциям без погодного источника (`source=null`,
  `fresh=false`) и намеренно остаются `null`.
- Архивный replay теперь охватывает следующий UTC-файл, необходимый для
  вечера американского локального дня, и связывает официальный исход только
  через resolved token settlement после построения ценовой траектории.
- Повторный рыночный прогон покрывает 18/18 контрольных город/дат: 103 888
  наблюдений, 387 реальных токенов, 387 исполнимых серий. Официальный исход
  связан для 17/18; Гонконг за 31 июля остаётся `open_or_unconfirmed`.
- Подробный отчёт: `docs/SCREENSHOT_18_REPLAY_REPORT_2026-08-01.md`.
- Полный локальный прогон: `4415 passed`, `21 skipped`, `178 subtests passed`.
- v9 на сервере 68: 25 входов, 23 открыты, 1 официально закрыт, 1 закрыт
  provisional-заменой; доказательные ворота `1/20` и `1/3`, integrity `PASS`.
- Safety подтверждён: `paper_only=true`, `shadow_only=true`, orders/Telegram/
  live/risk изменений нет.
- Сервер 174 в 06:22 UTC был штатно перезапущен во время `apt-daily-upgrade`
  (systemd re-exec), а не этим ремонтом. Все три наблюдательные службы активны;
  Telegram watcher выключен.

Ограничение: старые changed-only журналы не позволяют задним числом доказать
одновременный полный стакан current/NO/+1/+2 на каждом историческом timestamp.
Рыночные траектории 18 случаев доказаны, но недостающие неизменившиеся книги
не синтезируются. Полный единый расчёт доказывается проспективно на новых
атомарных снимках; уже замороженные паспорта v9 не переписываются.

## Дополнение 2026-08-01 10:30 Europe/Kiev: атомарный паспорт стаканов

- Сборщик переведён на `temperature_ladder_books_v2`. Каждый полный снимок
  получает один `capture_generation_id`; тот же идентификатор записан во все
  строки стаканов и в погодные факты. Полный `latest.json`, `state.json` и
  `status.json` публикуются атомарной заменой.
- Каждая строка явно хранит хеш сборщика доказательств, bid/ask, обе глубины,
  спред, верхние уровни, исполнимость `$1` и статус применения комиссии
  версионированным paper-контрактом. Пустой стакан или отсутствующий источник
  остаются наблюдением `unavailable/source_missing`; новых фильтров нет.
- Для US официальный AWC/NWS/Synoptic fallback теперь переносит точный UTC и
  местное время наблюдения, источник и часовой пояс. Значения `fresh` и
  `date_aligned`, которыми пользуется замороженная v9, намеренно не менялись.
- Добавлен отдельный read-only verifier и автоматический health timer. Он
  проверяет схему, свежесть, единое поколение, хеш сборщика, четыре роли
  `current YES/current NO/+1/+2`, bid/ask, глубину, спред, исполнение и safety.
  Недоступная рыночная роль сохраняется как предупреждение, а не торговый
  запрет.
- Финальный server-68 canary прошёл два изолированных поколения:
  `1738/1738` и `1738/1738` успешных книг, ошибок 0, два разных generation id,
  итог `PASS`. Пик памяти 72.9 МБ, CPU ограничен 15%; production до PASS не
  менялся.
- После развёртывания production-циклы прошли: общий `1738/1738`, US
  `308/308`, ошибок 0. Автоматический health — `PASS`, failed units — 0.
  Хеш сборщика на Mac и server 68:
  `553d7c88ac527a499584b342e1301f6ee586564c86c13e1959e6c8f21759907c`.
- Хеши замороженной v9 не изменились: adapter
  `e392f5d11abdfa3cda47f557b3a7170910de1791e52e67d939e9ef0b8b9c000d`,
  contract
  `4af42063a27b9e84e1d2dc9c9e374264b499942d3953fedfdbe3eb7a250a51b8`.
  Выбор, замена, комиссии и пороги v9 не менялись.
- Аудит честно разделяет эпохи: все нынешние 26 замороженных паспортов —
  `pre_atomic_capture_passport`; они не переписаны. Новые входы будущих дат
  будут автоматически попадать в `post_atomic_capture_passport`.
- Текущие доказательные ворота v9: `2/20` официальных закрытий и `1/3`
  независимых дней; статус reconciliation —
  `COLLECTING_MORE_OFFICIAL_CLOSES`, integrity `PASS`.
- Повторный архивный контроль 18 случаев остаётся `18/18` по рынку и `17/18`
  по официальному settlement. Hong Kong 31 июля всё ещё
  `open_or_unconfirmed`; автоматический settlement refresh активен.
- Финальная локальная проверка: `4423 passed`, `21 skipped`,
  `178 subtests passed`; после последней диагностической правки — ещё 37
  целевых тестов. `py_compile` и `git diff --check` чистые.
- Server 174 не изменялся: три наблюдательные службы active/running,
  `NRestarts=0`, кэш `status=ok`, 47 городов, 1738 quote rows, данные свежие.
- Live, Telegram, risk и orders не менялись; во всех новых снимках и проверках
  `paper_only=true`, `live_enabled=false`, `orders_sent=false`,
  `telegram_sent=false`, `risk_changed=false`.

## Дополнение 2026-08-12 19:37 Europe/Kiev: приоритет exact-settlement receipt

- Причина малого покрытия локализована: WU-сборщик корректно запускается до
  ladder, но намеренно ограничен восемью запросами на цикл при 46 текущих
  station-day. До ремонта приоритет получали только четыре почти готовых
  `CONFIRMED_FACT_LAG_YES`; перспективный post-peak кандидат мог ждать общей
  ротации и получить exact-settlement receipt слишком поздно.
- Добавлен bounded prewarm для `POST_PEAK_UPPER_NO`: только в
  `EXPECTED_PEAK_WINDOW`, только при исполнимом входе, ожидаемом after-cost
  результате не меньше `$0.05` на paper `$1` и только если остаются разрешённые
  prewarm-причины. Отрицательные, неисполняемые и уже физически пробитые
  NO-корзины не получают приоритет. Лимит запросов `8`, формулы и разрешения на
  деньги не менялись.
- На точном предремонтном server68 fixture приоритет расширился `4 -> 5`:
  `EGLC`, `EHAM`, `EPWA`, `LIMC` плюс `SAEZ`. Overflow остался `0`, три слота
  общей ротации сохранены.
- Две естественные генерации 16:30 и 16:35 UTC прошли без ошибок: `8/8`
  fetch, priority `5/5`, `decision_relevant_coverage_status=PROVEN`. SAEZ в
  обеих atomic-генерациях получил точный receipt той же генерации с возрастом
  `0.167` минуты; после пересчёта у него остался только честный blocker
  `post_peak_cooling_not_confirmed`.
- Связанный suite: `266 passed`; runtime identity server68 `163/163 PROVEN`,
  manifest `server68-wu-settlement-candidate-priority-v1-20260812`. WU цикл
  занял около 10 секунд и 1.64 CPU-секунды; серверный лимит и расписание не
  расширялись.
- Текущий source-authority overall всё ещё может быть `BROKEN/NO_EVIDENCE` для
  других неперспективных или конфликтных городов. Этот статус не скрыт и не
  ослаблен: ремонт гарантирует своевременное доказательство выбранным
  перспективным кандидатам, а не делает все 46 рынков доказанными одновременно.
- Safety: `paper_only=true`, `shadow_only=true`, decision influence/orders/
  Telegram/live/risk остаются `false`.
# UPDATE 2026-08-21 — TRANSITION V2 REAL ATOMIC ADAPTER (READ-ONLY)

- Добавлены `core/transition_dataset_adapters_v2.py` и причинные regression
  tests. Адаптер принимает только PROVEN atomic bundle, связывает
  station/date/generation и берёт настоящий exact-next token только из
  `higher_step_1_yes`; арифметического token fallback нет.
- Три реальные read-only копии Server68 проверены локально: LTAC lag 24 s и
  SBGR lag 5752 s дали causal rows; KLGA lag 6173 s был правильно отклонён как
  `REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK`, потому что 83°F успел стать 85°F.
- Добавлен read-only feature coverage contract: реальные совместимые строки
  сейчас имеют 8/29 обязательных групп, поэтому `NOT_READY_FOR_MODEL`.
- Targeted scope: 31 passed; соседний старый suite по-прежнему имеет 18 отказов
  из-за отсутствующего `config/station_max_jump_forward_cohort_v1.json`.
- V2 остаётся выключенным: нет runtime consumer, activation boundary, owner,
  position или economic entry. Следом нужен causal feature coverage report;
  P(next) model до него не обучать.
- Dale Proof:
  `docs/TRANSITION_TRADING_V2_CAUSAL_DATASET_ADAPTER_DALE_PROOF_2026-08-21.md`.

## Full archive coverage continuation

- Полностью просканирован read-only snapshot: 4043 bundles, 46 stations,
  3671 causal rows, 188 superseded, 184 source validation NO_EVIDENCE,
  unreadable=0.
- Atomic lag: median 13 s, p95 117 s, max 11604 s.
- MPMG: 0/45 causal rows; 36 source incomplete, 9 exact event missing/duplicate.
- Первый scan доказал 8/29 групп. После causal enrichment покрыты sequence
  3567/3671, velocity/time-since-high 3542, acceleration 3527, peak timing
  3441, forecasts 3405, aviation weather 3627–3668, source freshness 3671,
  City Passport 527. Historical plateau/reheat отсутствуют во всех строках;
  model_ready=0, поэтому P(next) baseline пока намеренно не обучался.
- Воспроизводимый builder:
  `work/build_transition_feature_coverage_v2.py`.
- Отчёт:
  `docs/TRANSITION_TRADING_V2_ARCHIVE_COVERAGE_2026-08-21.md`.
