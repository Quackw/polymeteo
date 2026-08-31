# Exact book latency and safe acceleration audit

Дата: 2026-08-29  
Режим: read-only  
Вердикт: **PROVEN AUDIT**

## Короткий вывод

Сам запрос exact CLOB book не создаёт минутную задержку. На пяти новых
естественных reached он занял `0.198–1.216 s`. Время теряется раньше:

1. `source_first_seen → trigger claim`: `80.677–137.010 s`;
2. `claim → request`: `3.689–4.212 s`;
3. ожидание уже существующего сериализованного atomic worker после request:
   `1.149–69.683 s`;
4. подготовка 22 station-day token rows до начала exact HTTP:
   `1.398–4.511 s`;
5. exact HTTP: `0.198–1.216 s`;
6. окончание остальных token fetch/write после получения exact book:
   `0.476–1.032 s`;
7. `book → card`: `9.783–42.244 s`.

Модель для ускорения менять не требуется.

## Естественные события

`request→token` ниже означает фактическое время от создания request до начала
HTTP по доказанному target token. Event и token сейчас берутся из одной строки
локального quote cache и не имеют независимых clocks.

| station | reached | source→request | request→token HTTP start | token→book | book→card | source→book | source→card | rows fetched | exact identity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| LLBG | 32→33 | 93.638 s | 74.194 s | 0.362 s | 42.244 s | 168.194 s | 210.438 s | 22 | PROVEN |
| EDDM | 19→20 | 140.855 s | 38.400 s | 1.216 s | 12.342 s | 180.470 s | 192.812 s | 22 | PROVEN |
| LTAC | 20→21 | 114.960 s | 58.952 s | 1.135 s | 9.783 s | 175.047 s | 184.829 s | 22 | NO_EVIDENCE: market has `≤21`, selected row was `22` |
| OEJN | 37→38 | 116.851 s | 71.506 s | 0.198 s | 12.041 s | 188.555 s | 200.596 s | 22 | PROVEN |
| UUWW | 18→19 | 84.889 s | 4.599 s | 0.244 s | 11.203 s | 89.732 s | 100.936 s | 22 | PROVEN |

После evidence boundary Canary насчитал четыре измеренные exact cards, все
`≤300 s`, max `188.555 s`, delivery gaps `0`, trading mutations `0`. LTAC не
входит в доказательные exact cards, потому что exact-next identity честно не
подтверждена.

## Реальный путь к стакану

- Worker: `work/capture_station_max_jump_atomic_v1.py::process_request`.
- Station-day collector: `work/capture_temperature_ladder_books.py::capture`.
- HTTP: `work/capture_temperature_ladder_books.py::fetch`.
- Endpoint: `GET https://clob.polymarket.com/book?token_id=<exact token>`.
- Token берётся из
  `/opt/polymeteo_executor/data/polymarket_connection_quote_cache.json`.
- Для одного event/date cache уже содержит event slug, все token IDs и bucket
  labels до появления reached.
- Causal worker фильтрует cache по station/date, но затем запрашивает все 22
  YES/NO token rows, а не только exact-next.
- Перед HTTP `enrich_targets()` повторяет weather/source/model enrichment для
  всех 22 строк.
- Каждый `fetch()` создаёт новый `urllib.request.Request` и вызывает
  `urllib.request.urlopen`. Общего opener/session/pool нет.
- В самом `fetch()` нет retries/backoff: один timeout `8 s`, затем error.
- Отдельный source-sync retry может повторить весь 22-token capture до трёх раз
  с задержкой 8 секунд, но у всех пяти приведённых natural cases был ровно один
  attempt.

## TCP/TLS и keep-alive

Read-only curl probe Server68 по exact LLBG token:

| режим | DNS | connect | TLS | total |
|---|---:|---:|---:|---:|
| новый процесс 1 | 0.214 s | 0.215 s | 0.380 s | 0.402 s |
| новый процесс 2 | 0.177 s | 0.178 s | 0.339 s | 0.376 s |
| первое соединение reuse-run | 0.182 s | 0.184 s | 0.357 s | 0.385 s |
| второй запрос по тому же соединению | ~0 | ~0 | ~0 | 0.022 s |
| третий запрос по тому же соединению | ~0 | ~0 | ~0 | 0.021 s |

Handshake заметен относительно самого HTTP, но почти не влияет на текущую
минутную end-to-end latency. Persistent connection безопасно может убрать
примерно `0.3–1.1 s` с одного запроса, но само по себе не превратит полный путь
в секунды.

## Pre-resolve

Pre-resolve технически возможен уже сейчас. Canonical quote cache содержит
точные соответствия `station + local_date + bucket label + side → event slug +
token_id`. Для LLBG, EDDM, OEJN и UUWW token из cache совпал с immutable natural
snapshot.

Обязательная защита: соответствие должно учитывать bucket semantics. На LTAC
reached `20`, ожидаемый exact-next `21`, но рынок имеет нижнюю корзину `≤21` и
следующую exact корзину `22`. Atomic collector получил book `YES22`, однако
Canary сохранил `EXACT_NEXT_IDENTITY_NOT_PROVEN`, поэтому entry/action не было.
Нельзя превращать `22` в замену отсутствующего exact `21`.

## Streaming

В текущем Polymeteo websocket/market-stream consumer отсутствует. Официальный
[Polymarket Market Stream](https://docs.polymarket.com/market-data/realtime-data)
поддерживает подписку по token IDs и события `book`, `price_change`,
`best_bid_ask`, `tick_size_change`, `new_market`, `market_resolved`.

Streaming способен дать почти немедленный локальный snapshot после reached,
но его нельзя просто добавить вторым writer. Нужны:

- один canonical owner локального book state;
- bootstrap от полного `book`;
- применение последующих price changes;
- freshness TTL по server timestamp и local receive time;
- reconnect с обязательным full-book resync;
- gap quarantine. В опубликованной форме события содержат timestamp/hash, но
  отдельный монотонный sequence number в изученном контракте не показан;
- immutable copy-on-reached с hash и точным token identity;
- запрет использовать stale state после reconnect или неизвестного gap.

Подписка заранее на весь рабочий fleet означала бы порядка 102 events × до 22
tokens и создала бы заметную постоянную network/RAM нагрузку. Для Server68 это
не лучший первый ремонт, особенно при текущем disk/load pressure.

## Рекомендуемые варианты

### A. Рекомендуемый: pinned pre-resolve + exact-token-first в том же writer

После request существующий atomic owner:

1. читает одну доказанную cache generation;
2. fail-closed разрешает ровно exact-next bucket;
3. первым делает один CLOB GET exact token;
4. немедленно сохраняет immutable target snapshot;
5. затем достраивает остальные необходимые роли и card тем же writer.

Ожидаемо:

- request→exact book: `0.5–3 s` вместо `5–75 s`;
- 1 primary request вместо 22 до фиксации target book;
- CPU/network ниже текущих;
- shared writer не появляется;
- модель и итоговые формулы не меняются.

Чтобы не изменить результат модели, card можно публиковать только после
прежней проверки всех обязательных ролей; ранний target snapshot является
evidence, а не разрешением сделки.

### B. Connection pool внутри того же canonical worker

Ожидаемый exact HTTP: `0.02–0.10 s` на тёплом соединении вместо
`0.20–1.22 s`. RAM overhead — единицы MB, CPU ниже из-за меньшего числа TLS
handshakes. Это полезное дополнение к A, но слабый самостоятельный ремонт.

### C. Websocket local book

Потенциально миллисекунды от reached до snapshot, но высокий архитектурный
риск: long-running state, reconnect/gaps/freshness и риск второго writer.
Рекомендация — не внедрять до отдельного shadow canary на малом frozen token
set.

## Что всё ещё не даст секунды end-to-end

Даже вариант A оставит `source_first_seen→request` около `85–141 s`, потому что
Server68 узнаёт новый executor high-water через минутный
`weather-executor-state-pull.timer`, а generation/pull могут потребовать больше
одного цикла. Для полного пути в секунды нужен отдельный проект безопасной
event-driven доставки immutable source receipt `Server174 COMPUTE → Server68
CONSUME`; повышать глобально частоты timers нельзя.

## Safety и состояние

- Никакие runtime-файлы, units, timers или credentials не изменялись.
- Сервисы не перезапускались.
- Выполнены только чтение evidence и несколько публичных CLOB GET.
- Canary: `trading_mutations=0`, `paper_entry_allowed=false`,
  `owner_creation_allowed=false`.
- Live/orders/risk/Telegram не менялись и не включались.
- Server174 executor: active, `NRestarts=0`.
- Paper/PnL файлы продолжали штатно обновляться фоновыми runtime-циклами; аудит
  не был их writer и не выполнял пересчёт или backfill.

## Итог

Основной источник exact-book latency установлен фактически. CLOB медленным не
является. Самое безопасное следующее ускорение — **A + затем B**, без websocket
на первом этапе. Оно ускорит `request→book` до единиц секунд и снизит нагрузку,
но для полного `source_first_seen→book` в секунды отдельно потребуется
безопасная доставка source event между серверами.

