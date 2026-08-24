# Polymeteo Weak-Link Repair V1 — Dale Proof

Дата: 2026-08-22.

## Простой итог

Технические слабые звенья найдены и минимально исправлены. Свежая карточка
больше не должна ждать тяжёлый пересчёт погодных пакетов; стакан сохраняет
биржевые identity, minimum order и tick size; WAITING может append-only перейти
в ACCEPTED; задержка `reached → ready` явно проверяется против 300 секунд.

Ремонт установлен только в read-only аналитический контур Server68. Двух новых
независимых station-day после финальной границы пока нет, поэтому общий вердикт
остаётся `NEEDS_EVIDENCE`, а не `PROVEN`.

## Найдено

1. Общий CLOB fetcher получал, но не сохранял `min_order_size`, `tick_size`,
   `asset_id` и `market` condition.
2. Edge projection не мог безопасно проверить полную связь token/condition и
   мог оставить ранний WAITING неизменным после появления причинного стакана.
3. `edge_observed_at_utc` раньше наследовал время probability observer, то есть
   мог стоять до фактического получения стакана.
4. Timestamp из CLOB ошибочно трактовался как время нашего запроса, хотя это
   время последнего изменения биржевого стакана.
5. Worker пересчитывал старый архив при каждом запуске. На Server68 это заняло
   около 131 секунды и создавало риск задержки свежего события старым backlog.

## Причина

Контракты между сборщиком, market evidence и edge projection сохраняли не всю
provenance и использовали стабильный observation id как единственную
идемпотентную строку. Одновременно projection строился как полный rebuild, хотя
его журналы append-only.

## Исправлено

- Сохранены фактические bid/ask ladders, depth, min order, tick size,
  request/receive clocks, token asset и market condition.
- Добавлена строгая проверка:
  `station + local_date + generation + token + condition + market slug`.
- Поздний или неоднозначный стакан не угадывается: карточка остаётся WAITING,
  REJECTED или INVALID.
- WAITING → ACCEPTED записывается новой immutable revision; старая строка не
  переписывается.
- Venue last-update timestamp отделён от наших request/receive clocks.
- Неизменные старые строки полностью пропускаются; свежие/изменённые
  обрабатываются отдельно.
- Добавлен systemd path-trigger по новому market evidence.
- `transition_to_ready_seconds > 300` получает видимый
  `TRANSITION_TO_READY_LATENCY_EXCEEDED` и не засчитывается как canary.
- Canary требует и decision, и edge observation после финальной boundary.

## Не тронуто

FULL/SIMPLIFIED, погодные признаки и формулы, bucket selection, thresholds,
sizing, TP, owner, replacement, portfolio, risk, позиции, cohort и PnL не
менялись. Контур имеет `economic_action=NONE`, `decision_influence=false`,
`paper_entry_allowed=false`, `order_path_allowed=false`.

## Latency до / после

- Старый полный Server68 edge projection: около `131 s` wall time.
- Первый промежуточный incremental run: `70.18 s`.
- Финальный fresh-first runtime run: `72.40 s` при CPUQuota 15% и параллельной
  штатной нагрузке сервера.
- Два доказанных события до финальной boundary имели
  `transition_to_ready_seconds = 28.275015` и `222.941513`; оба меньше 300,
  но они не засчитываются в forward canary.
- После финальной boundary новых пригодных station-day пока нет.

## Forward canary

`0/2` после
`server68-weak-link-edge-fresh-first-v1-20260822T083630Z`
(`2026-08-22T08:36:30Z`). Старые EHAM/LLBG и другие события не перенесены через
границу.

Market identity repair имеет отдельную более раннюю boundary
`server68-weak-link-market-identity-v1-20260822T082100Z`. Две независимые
runtime-части не переключались одной границей.

## Tests и runtime health

- Узкие тесты: `25 passed` в финальном проверенном срезе; весь накопленный
  targeted scope ранее прошёл `85 passed`.
- Полный suite: `6000 passed, 29 skipped, 180 subtests passed`.
- Runtime identity: `203/203 PROVEN`.
- Runtime topology: `PROVEN`; failed units: `0`.
- Server68: disk `77%`, RAM available `2.7 GiB`, swap used `67 MiB`.
- Общий evidence health остаётся `NEEDS_EVIDENCE`, потому что отсутствуют два
  новых естественных canary, а не из-за аварии runtime.

## Backup и rollback

Backup:
`/opt/weather-hunt/backups/weak-link-repair-v1-20260822T081950Z`.

Rollback: восстановить из backup только изменённые code/config/systemd/state
файлы Weak-Link V1, вернуть предыдущую edge boundary, выполнить daemon-reload
при возврате path unit и повторно запустить read-only health audit. Торговые
сервисы для rollback не требуются.

## Dale Proof

Claim: Weak-Link Repair V1 устраняет доказанные технические потери и даёт два
новых независимых station-day с полной цепочкой не дольше 5 минут.

Verified scope: реализация, regression/full suite, установленная identity,
runtime wall time, write confinement и нулевые полномочия доказаны; два новых
forward station-day ещё не наблюдались.

Atomic verdicts:

- Полная CLOB provenance сохраняется и проверяется — `PROVEN` — source,
  targeted tests и установленный runtime identity `203/203`.
- WAITING может перейти в ACCEPTED без переписывания истории — `PROVEN` —
  append-only regression и runtime revisions.
- Старый backlog не занимает десятки минут — `PROVEN` в проверенном runtime
  срезе — `131 s → 72.40 s`.
- Ремонт не имеет торговых полномочий — `PROVEN` — systemd write confinement,
  safety contract и `economic_action=NONE`.
- Два независимых natural canary после boundary укладываются в 5 минут —
  `UNPROVEN` — текущий счёт `0/2`.

Primary signal: Server68 runtime после финальной boundary завершил projection
за `72.40 s`, identity `203/203`, topology PROVEN, canary `0/2`.

Contradictions: отсутствуют. Изменения owner/portfolio hashes во время длинного
аудита отмечены как конкурентная работа внешних штатных компонентов; сам edge
unit ограничен отдельным write root и не импортирует торговый путь.

## Вердикт

`NEEDS_EVIDENCE`.

Следующая решающая проверка: дождаться двух новых независимых station-day после
08:36:30Z и для каждого доказать reached, FULL/SIMPLIFIED, exact identity,
bid/ask/depth/minimum/tick, исполнимую цену и `transition_to_ready <= 300 s`.

