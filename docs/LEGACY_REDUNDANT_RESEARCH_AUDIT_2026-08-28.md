# Legacy / Redundant Research Audit — 2026-08-28

## Verdict

Read-only audit. Никакие timers/services/cron не отключались, расписания не
менялись, outputs/state не удалялись и между серверами ничего не переносилось.

На Server68 действительно есть работающая историческая нагрузка, которая уже
не соответствует современной архитектуре. Самый крупный случай — часовой
`weather-b06-source-lag-shadow`: последний цикл занял `1046 s`, использовал
`167.53 CPU s`, достиг ровно `500 MiB MemoryMax` и повторно прочитал
`5,657,847,263` bytes сегодняшнего ladder journal в режиме `full`. При этом
runner смешивает старый B06-эксперимент, два WU-эксперимента, общий ledger и
два системных отчёта.

Немедленное удаление всего B06 пока **не доказано безопасным**, потому что его
старые outputs имеют живых старых consumers. Но уже доказано, что:

- вызов `build_strategy_ledger.py` внутри B06 дублирует отдельный
  `weather-strategy-ledger.timer`, работающий каждые 2 минуты;
- вызов `build_active_market_coverage_reconciliation.py` дублирует тот же шаг
  в `weather-three-layers-audit`, работающем дважды в час;
- `B10_SHADOW_SIGNAL_ROUTER -> SYSTEM_END_TO_END_CONTRACT` образует старую
  терминальную ветку без машинного consumer; её gate всё ещё требует
  `10–20 B04/B06`, тогда как каноническая freeze-цель проекта уже другая;
- `official_max_revision_*` не имеет машинного consumer;
- `weather_dynamics_research` пишет 77 MB артефактов без машинного consumer.

## B06: фактические девять шагов

Последний естественный route: `2026-08-28 08:17:04–08:34:30 UTC`. Время
отдельных шагов восстановлено по timestamp их outputs/stdout. CPU/RAM доступны
в systemd только для всего cgroup, поэтому недоказанные per-script значения не
придумываются.

| # | Компонент | Читает | Пишет | Машинные consumers | Частота / последнее использование | Цена | Вердикт |
|---:|---|---|---|---|---|---|---|
| 1 | `build_b11_provisional_official_floor.py` | WU payload, B11 config/state, текущий `temperature_ladder_books/latest.json` | B11 state + дневной report | B06 recovery; settlement-source alignment | внутри B06 hourly; использован в route 28 Aug | около 15 s wall в наблюдавшемся route; отдельные CPU/RAM не доказаны | `MERGE` в современный source-lead/divergence intake; до переноса consumer не разрывать |
| 2 | `build_official_max_revision_journal.py` | 1,226 сохранённых `peak_shift_wu_raw` provider-day payload | state, scan cache, append-only revision journal, summary | `0` найденных машинных consumers | hourly внутри B06; обновлён 08:17:47 UTC | около 16 s wall; 11.7 MB state/cache/journal | `ARCHIVE` либо `MERGE` в Source Divergence revision lifecycle |
| 3 | `build_b06_source_lag_recovery.py` | arbiter, B11, overrides, дневной multi-GB book journal | review queue, relevant-books cache, B06 recovery report | strategy ledger, B10 router, B06 scorecard | hourly; report использован ledger/router в том же route | доминирует в cgroup: нынешний scan `full`, 5.66 GB read, service 167.53 CPU s, 500 MiB peak, 17m26s wall | `REMOVE_CANDIDATE` после доказанного mapping на Source Lead / Operational Edge и архивации старого evidence |
| 4 | `build_wu_only_lag_shadow.py` | model/calibration, ladder books, prior WU-only state | WU-only state + daily JSON/MD | B06 scorecard, confirmed-heating research, multi-degree choice, strategy ledger | hourly; использован 08:34 UTC | менее 1 s wall в последнем route; state 126 KB | `MERGE`; семантически пересекается с Source Lead/Operational Edge, но consumers ещё живы |
| 5 | `build_wu_fast_lag_shadow.py` | `wu_fast_current_state`, WU-only helpers, prior state/books | WU-fast state + daily JSON/MD | B06 scorecard | hourly; использован 08:34 UTC | около 13–18 s wall; state 978 KB | `MERGE/ARCHIVE`; старый provisional WU experiment, не канонический FAST/CONTROL proof |
| 6 | `build_strategy_ledger.py` | B06/WU и другие strategy reports | ledger JSON/CSV/MD, state, 14.5 MB events journal | operator portfolio, exposure conflict gate, compact portfolio, system contract | **отдельно каждые 2 min** и ещё раз внутри B06 | отдельный запуск 0.21 CPU s / ~2 s wall | `KEEP`, но удалить только дублирующий вызов из B06 после отдельного change approval |
| 7 | `build_b10_shadow_signal_router.py` | исторические B04/B06 reports | B10 JSON/MD | только старый system end-to-end contract | hourly внутри B06; использован 08:34:28 UTC | около 2 s wall; 185 KB | `ARCHIVE`; target/gate устарел и не является текущим activation proof |
| 8 | `build_active_market_coverage_reconciliation.py` | day ladder replay, source alignment, execution snapshot, runtime state, quarantine | coverage JSON/MD | three-layers audit, system contract | внутри B06 и отдельно twice-hourly через three-layers | около 1 s wall; 3 KB | `MERGE/REPAIR`; сейчас сообщает `official_source_contract_cities=2` и одновременно `PASS`, поэтому не заменяет современный transition fleet health |
| 9 | `build_system_end_to_end_contract.py` | source/ladder/execution, ledger, B10, scheduler, coverage | system contract JSON/MD | `0` найденных машинных consumers | hourly внутри B06; обновлён 08:34 UTC | около 2 s wall; 4 KB | `ARCHIVE`; отчёт показывает старый `BROKEN_PIPELINE/source_contract` и старый B04/B06 gate |

## Producer → output → consumer conclusions

### ORPHAN_OUTPUT

- `official_max_revision_{summary,state,scan_cache,journal}`: producer найден,
  downstream reader не найден.
- `SYSTEM_END_TO_END_CONTRACT.{json,md}`: terminal report, downstream reader не
  найден.
- `outputs/research/weather_dynamics/*`: активный producer, downstream reader
  не найден; только human/research artifact.
- `source_lag_causal_state.json` из nightly profit audit: 117 bytes, downstream
  runtime consumer не найден.

### DUPLICATE_COMPUTE

- Strategy Ledger: B06 hourly + собственный timer каждые 2 минуты.
- Active Market Coverage: B06 hourly + `three_layers_audit` twice-hourly.
- B06/WU lag hypothesis пересекается по смыслу с современными Source Lead,
  Source Divergence и Operational Edge, но старый и новый layers нельзя
  автоматически сложить или удалить без identity-by-identity replacement map.

### LEGACY_EXPERIMENT

- B10 route и system end-to-end gate по B04/B06.
- B06 recovery как исторический source-settlement-override experiment. Он всё
  ещё технически жив, но не является каноническим Transition V2 proof.
- WU-only/WU-fast reports имеют живых старых research consumers; это
  `MERGE`, не немедленное удаление.

## Другие активные research/shadow контуры

| Контур | Фактический статус | Ресурс/объём | Consumer evidence | Вердикт |
|---|---|---:|---|---|
| Weather Dynamics Research | twice-hourly, 246 s wall, 34.32 CPU s/run, 38.9 MB peak | 77.0 MB outputs; примерно 68.6 CPU s/hour | consumer `0` | `ARCHIVE` первым безопасным этапом |
| Edge Lab | twice-hourly, 69 s wall, 13.04 CPU s/run | 105.7 MB outputs | operator portfolio и weatherbuck value board читают результат/state | `KEEP`; хороший кандидат на compute-offload, не на удаление |
| Flip Paper Shadow | hourly closeout-only, 107 s wall, 15.80 CPU s, 268.5 MB peak | 239.4 MB outputs | основной report terminal, но important-event/state side effects требуют отдельного lifecycle proof | `UNKNOWN` |
| Degree Choice | daily override, 274 s wall, 45.90 CPU s, 300 MiB peak | 278 KB output | multi-degree choice и priority-city comparison | `KEEP/MERGE` |
| Overnight Profit Audit | daily, 3 s wall, 9.99 CPU s | 117-byte state | runtime consumer `0` | `ARCHIVE_CANDIDATE` после проверки исторического report usage |
| Airport Degree Transition | свежий large state/journal | критический evidence layer | множество consumers: closeout, paper health, accounting, source-aligned, post-peak | `KEEP`; не legacy cleanup |
| Regional Model Lab | active external code root | small current CPU | three-layers audit consumer | `KEEP`, но вернуть под canonical Git/runtime identity |
| Official Source Bench | active external code root | small current CPU | public/operator surface; local machine consumer не найден | `UNKNOWN`; сначала доказать назначение, затем merge с source-fleet health |

## Цена грязи

Строго доказанная безмашинно-потребительская нагрузка:

- Weather Dynamics: `~68.6 CPU s/hour`, `~492 s wall/hour`, `77 MB` outputs.
- Старые B10/System/official-revision terminal branches: небольшая CPU часть
  часового B06, но их удаление из runner требует отдельного изменения.
- Nightly orphan: `~10 CPU s/day`, практически нулевой output.

Потенциально освобождаемая после replacement proof нагрузка всего B06:

- `167.53 CPU s/hour`;
- один `5.66 GB` full read/hour на текущем размере журнала;
- `500 MiB` peak cgroup memory/page cache;
- `288 MB` B06-family retained outputs/caches;
- 17 минут конкуренции с causal tasks в каждом часовом цикле.

Это означает: простая архивация доказанного orphan уже полезна, но главный
эффект даст не перенос B06 на Server174, а прекращение его hourly full replay
после доказанного замещения современными forward-only слоями.

## Четыре итоговых списка

### 1. НУЖНО ОСТАВИТЬ

- Strategy Ledger — живые paper/report consumers.
- Edge Lab — живой operator-portfolio consumer.
- Airport Degree Transition — много критических evidence consumers.
- Degree/Multi-degree Choice — живые research consumers.
- Regional Model Lab — живой consumer, но code identity нужно исправить.

### 2. НУЖНО ОБЪЕДИНИТЬ

- B11 + WU-only + WU-fast с Source Lead / Source Divergence / Operational Edge.
- Official max revision journal с revision lifecycle Source Divergence.
- Active Market Coverage с каноническим Transition Source Fleet Health.
- Official Source Bench с каноническим source-fleet health после доказательства
  его operator purpose.

### 3. МОЖНО АРХИВИРОВАТЬ

- Weather Dynamics Research — consumer `0`.
- B10 Shadow Signal Router + старый System End-to-End Contract.
- Nightly source-lag causal state, если human report dependency также не будет
  найдена.
- Старые immutable B06 caches/reports после sealing manifest; не удалять до
  остановки producer.

### 4. КАНДИДАТЫ НА УДАЛЕНИЕ

- Дублирующие вызовы Strategy Ledger и Active Coverage **из B06 runner**, не
  их отдельные канонические services.
- Весь `weather-b06-source-lag-shadow.timer/service` после таблицы replacement:
  `old output -> modern layer -> consumer equivalence -> forward freshness`.
- B10/System terminal generation после архивации последнего отчёта.

## Safe cleanup queue

1. Отдельным change: архивировать/остановить только Weather Dynamics, затем
   проверить failed units, topology, source→card latency и paper-state hash.
2. Отдельным change: убрать из B06 два доказанных duplicate steps — Strategy
   Ledger и Active Coverage; оставить их самостоятельные timers.
3. Построить replacement map B06/WU → Source Lead/Divergence/Operational Edge.
   Только если все живые consumers получают эквивалентную forward-информацию,
   seal B06 evidence и остановить весь hourly route.

## Additional architecture findings, not cleanup permissions

Existing Architecture Hygiene V1 independently found nine REDs: six
`CLOSEOUT_ONLY` services with entry-only dependencies and three active
noncanonical code roots. These are real architecture defects, but they are not
evidence that the corresponding components may be deleted. They require narrow
repairs under separate authorization.

## Safety

Transition V2, reached, atomic, exact bucket, model, filters, sizing, TP,
owners, paper positions, PnL and activation boundaries were not changed.
Live/orders/risk/Telegram remain disabled.
