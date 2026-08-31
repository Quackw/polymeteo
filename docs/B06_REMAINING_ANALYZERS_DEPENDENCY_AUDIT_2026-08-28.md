# B06 remaining analyzers dependency audit — 2026-08-28

## Verdict

```yaml
scope: 7 remaining analyzers inside weather-b06-source-lag-shadow.timer
audit_mode: READ_ONLY
runtime_checked: Server68 /opt/weather-hunt/new-chat
last_completed_natural_run: 2026-08-28T08:17:04Z..08:34:30Z

ARCHIVE: 4
REPLACE: 3
KEEP: 0
UNKNOWN: 0

can_stop_b06_now: NO
can_stop_b06_after_migrations: YES

proven_saving_after_full_retirement:
  cpu_seconds_per_hour: 167.530087
  logical_book_read_bytes_per_hour_lower_bound: 5657847263
  wall_seconds_per_hour: 1045.026
  cgroup_memory_peak_bytes: 524288000
  cgroup_swap_peak_bytes: 126982144
```

Основная цепочка `reached → atomic → Transition V2 → card → paper` не читает outputs семи анализаторов. Прямого влияния на выбор корзины, owners, sizing, TP, основной PnL или source→card delivery не найдено. Полностью остановить B06 сейчас всё же нельзя: три старых источника ещё читаются живыми отчётными/source-alignment контурами. Сначала надо перевести эти consumers, затем сделать canary эквивалентности и только после этого отдельно отключать timer.

## Доказательная база и границы

- Канонический Server68 подтверждён штатной ориентацией: `/opt/weather-hunt/new-chat` указывает на release `/opt/weather-hunt/releases/20260828T071100Z_postrepair_latency_health_v1`; проверка выполнена `2026-08-28T09:05:25Z`.
- B06 timer включён и запускается ежечасно в `*:17`; service выполняет один последовательный процесс `deploy/bin/run_serialized_weather_analysis.py --task b06_route`, `Nice=10`, `CPUQuota=20%`.
- Последний полностью завершённый естественный цикл: start `08:17:04Z`, exit `08:34:30Z`, status `0`, CPU `167.530087 s`, wall `1045.026 s`, memory peak `500 MiB`, swap peak `121.1 MiB`.
- Индивидуальные CPU и RAM семи шагов systemd не учитывает: все они выполняются внутри одного cgroup/process route. Поэтому ниже не выдумываются точные per-step CPU/RAM. Длительность шагов — наблюдаемая оценка по последовательности и timestamp outputs; точный per-step CPU/RAM помечен как недоказанный.
- B06 recovery сам записал `scan_mode=full`, `bytes_scanned=5,657,847,263`. Это доказанный нижний предел логического чтения за час. Полный route дополнительно читает capped tails WU и малые JSON; точный суммарный physical disk I/O не экспортируется unit и потому не заявляется.
- Поиск consumers выполнен в runtime `work/`, `deploy/`, installed systemd и cron. Root cron содержит только системные `e2scrub_all/sysstat`; B06 consumer в cron не найден.
- Четыре реально исполняемых файла отсутствуют в текущем Git checkout и сохранились в активном release из commit `041d1fa69bbc70158d080e829d321d3ce8a98d0a`: `build_official_max_revision_journal.py`, `build_b06_source_lag_recovery.py`, `build_wu_fast_lag_shadow.py`, `build_b10_shadow_signal_router.py`. Runtime bytes совпали с историческими файлами. Это архитектурный долг и дополнительная причина не переносить B06 как есть.

## Таблица семи анализаторов

| B06 analyzer | Inputs | Outputs | Live consumers | Современный аналог | Соответствие | Стоимость последнего route | Вердикт |
|---|---|---|---|---|---|---|---|
| `build_b11_provisional_official_floor.py` | `config/b11_provisional_official_floor.json`; текущий atomic ladder `outputs/temperature_ladder_books/latest.json`; WU daily payload; prior state | `b11_provisional_official_floor_state.json`; daily JSON | B06 recovery; `build_settlement_source_alignment_audit.py`, который свежо вызывается supervisor-контуром | event-contract/source authority + Source Lead | Частичное: современный контур строже связывает event/source, но старый alignment ещё дополняет ZGGG из B11 config | примерно `08:17:05–08:17:46` (около 41 s, включает source fetch); outputs 91,545 B суммарно; individual CPU/RAM не доказаны | `REPLACE` |
| `build_official_max_revision_journal.py` | `peak_shift_wu_raw_*/*.json`; state/cache | revision state/cache, journal, summary | Машинных consumers нет; только собственное последующее состояние | Source Divergence lifecycle | Частичное: modern layer видит FAST/AUTH lifecycle, но не является эквивалентом ретро-журнала WU revisions | примерно 8 s; 1,226 payload cache hits, 0 misses; 14.52 MB outputs; individual CPU/RAM не доказаны | `ARCHIVE` |
| `build_b06_source_lag_recovery.py` | arbiter daily; B06 evidence overrides; B11 daily; daily ladder JSONL; relevant-books cache | recovery daily; review queue; relevant-books cache | standalone Strategy Ledger; B10 внутри B06; dormant B06 scorecard | Source Lead + Operational Edge FAST/CONTROL | Частичное: modern layers дают forward exact-token causality, но не воспроизводят старый settlement-override cohort/PnL один к одному | примерно `08:17:54–08:34:01` (около 966 s, >92% wall); exact full scan 5.657847263 GB; current cache 9.77 MB; individual CPU/RAM не доказаны | `REPLACE` |
| `build_wu_only_lag_shadow.py` | live preprint pult CSV; prior state; previous/current ladder journals | state; daily JSON/MD | standalone Strategy Ledger; dormant B06 scorecard. Active confirmed-heating/multi-degree scripts импортируют helper-функции, но **не читают** WU-only output | Source Lead + Operational Edge | Частичное: B06 содержит `NO below reached` и upper-tail lanes, современные слои сравнивают exact-token FAST/CONTROL; экономику нельзя подменить | около 12 s; capped logical read до 2 passes × 96 MiB × 2 days; 297,195 B outputs; individual CPU/RAM не доказаны | `REPLACE` |
| `build_wu_fast_lag_shadow.py` | `wu_fast_current_state.json`; prior WU-fast state; previous/current ladder journals | state; daily JSON/MD | Живых output consumers нет; только dormant B06 scorecard. Импорт WU-only helpers не делает WU-only output зависимостью | Source Lead + Operational Edge | Современный контур функционально строже (identity, exact token, independent FAST/CONTROL books), но старые 504 cases не эквивалентны новой forward выборке | около 13 s; capped logical read того же порядка, что WU-only; 1.98 MB outputs; individual CPU/RAM не доказаны | `ARCHIVE` |
| `build_b10_shadow_signal_router.py` | historical arbiter daily + B06 recovery daily from `2026-07-17` | `B10_SHADOW_SIGNAL_ROUTER.json/.md` | Только System E2E внутри того же B06 route | Strategy Ledger + современные отдельные health reports | Частичное: B10 — старый render B04/B06 promotion gate, современный ledger/health не обязаны повторять его старую метрику | около 2.5 s; 185,223 B outputs; external machine consumer 0 | `ARCHIVE` |
| `build_system_end_to_end_contract.py` | settlement alignment; day ladder; execution snapshot; Strategy Ledger; B10; old scheduler status; Active Coverage | `SYSTEM_END_TO_END_CONTRACT.json/.md` | Внешних machine consumers нет | transition source fleet health + paper evidence health + topology/runtime health | Частичное, но современное покрытие полнее. Старый contract сейчас сообщает `BROKEN_PIPELINE` из-за своего устаревшего `source_contract` link и не является authoritative health | около 1.5 s; 4,271 B outputs; external machine consumer 0 | `ARCHIVE` |

Суммарный текущий объём outputs именно этих семи семейств — около `210,142,142 B` (`200.4 MiB`). Это не основание удалять историю: при последующем выводе её надо запечатать как audit evidence.

## Реальные consumer-цепочки

### 1. B11

```text
B11 config + WU + current atomic ladder
  → b11_provisional_official_floor_<date>.json
    → B06 recovery
    → build_settlement_source_alignment_audit.py
      → settlement_source_alignment_audit_<date>.json
        → Active Coverage / старые launch/report consumers
```

На `2026-08-28` B11 создал один ZGGG candidate. Поэтому это не мёртвый producer. Но его живой source-alignment consumer должен перейти на точный event-contract/source-authority registry, а не на B11-specific supplement.

### 2. B06 recovery и WU-only

```text
b06_source_lag_recovery_<date>.json ─┐
                                     ├→ standalone Strategy Ledger
wu_only_lag_shadow_<date>.json ──────┘

b06_source_lag_recovery_<date>.json → B10 → System E2E → no external consumer
```

Strategy Ledger реально активен отдельным `weather-strategy-ledger.timer`; последний standalone run `09:07:51–09:07:55Z` завершился status `0`. Значит эти два источника нельзя просто лишить обновления, пока ledger contract не переведён на frozen legacy receipt или явно не прекращает принимать новые B06 cohorts.

### 3. Official revisions, WU-fast, B10, System E2E

- Official revision: external consumer `0`.
- WU-fast: live external consumer `0`; B06 scorecard source существует, но active unit/cron и свежий daily scorecard не найдены.
- B10: consumer только System E2E того же route.
- System E2E: external consumer `0`.

Это замкнутая legacy-ветка. Её outputs следует сохранить, но продолжать ежечасный пересчёт для современной системы не требуется.

## Strategy Ledger и Active Coverage — два подтверждённых дубля внутри route

### Strategy Ledger

- B06 вызывает ровно `work/build_strategy_ledger.py` без особых аргументов и пишет общий `outputs/STRATEGY_LEDGER.json`.
- Независимый `weather-strategy-ledger.timer` enabled и запускает тот же script.
- B06 закончил запись ledger около `08:34:27Z`; standalone timer перезаписал тот же canonical output в `09:07:55Z`.
- У B06-вызова нет отдельного output, schema или consumer.

**Вердикт:** B06-копия полностью дублирует standalone producer. Удаление только embedded invocation после отдельного ремонта не лишает систему ledger, но сам ledger пока читает два legacy B06 source-файла.

### Active Coverage

- B06 вызывает ровно `work/build_active_market_coverage_reconciliation.py` и пишет общий `ACTIVE_MARKET_COVERAGE_RECONCILIATION.json`.
- Независимый `weather-three-layers-audit.timer` enabled (`*:17,47`) и запускает serialized task, первым шагом которого является тот же Active Coverage script.
- B06 записал coverage около `08:34:29Z`; standalone route обновил тот же output в `08:47:05Z`.
- У B06-вызова нет отдельного output или уникального consumer.

**Вердикт:** B06-копия полностью дублирует standalone producer.

## План для трёх `REPLACE`

| Старый consumer | Старый output | Новый источник | Проверка эквивалентности |
|---|---|---|---|
| settlement source alignment | B11 config + B11 daily report | exact event-contract/source-authority registry для ZGGG и всех активных events | На двух local-day сравнить `provider/station/unit/local_date/resolution rule`; новый отчёт должен содержать те же доказанные identity без B11 supplement; unsupported должен fail closed |
| Strategy Ledger | `b06_source_lag_recovery_<date>.json` | immutable `legacy_b06_settlement_override_receipt` для уже существующих cohorts; новые forward cases — только отдельные modern shadow ledgers, без смешивания | Побайтово/семантически сравнить trade-group ids, exposure keys, entry/exit proof и PnL до/после; combined PnL и overlap exclusions идентичны |
| Strategy Ledger | `wu_only_lag_shadow_<date>.json` | immutable `legacy_b06_wu_only_receipt`; Source Lead/Operational Edge остаются отдельными forward experiments, не объявляются эквивалентной историей | До/после совпадают все старые rows и hashes, новых B06 rows = 0, modern shadow PnL не складывается с legacy PnL |

`WU-fast` не требует consumer migration: его history/state достаточно запечатать. Активные confirmed-heating и multi-degree используют только helper-код из `build_wu_only_lag_shadow.py`; остановка B06 timer не ломает импорт. Удалять сам module нельзя, пока helpers не будут вынесены или consumers не переписаны.

## Влияние возможного отключения

| Контур | Прямое влияние семи outputs | Доказательство |
|---|---|---|
| paper entries / reached / Transition V2 / exact bucket | нет | Ни один runtime consumer в причинной цепочке outputs не читает |
| owners / основной PnL / TP / sizing | нет прямого | Только shadow/measurement Strategy Ledger читает recovery и WU-only; authoritative paper state не является writable target B06 |
| source→card delivery | нет | Современные Source Lead, Source Divergence, Operational Edge и fleet health имеют отдельные active timers/state paths |
| evidence / health | старый legacy evidence изменится | B10/System E2E перестанут обновляться; поэтому их надо явно retired/archived, а не оставлять stale как будто active health |
| settlement source alignment | да, пока B11 не заменён | Alignment code использует B11 config/report как supplement для ZGGG |
| combined research ledger | да, пока legacy receipts не заморожены | standalone ledger читает B06 recovery и WU-only daily files |

## Ответы на четыре вопроса

1. **Можно архивировать уже после фиксации evidence: 4 из 7** — Official Revision, WU-fast, B10, System E2E.
2. **Требуют миграции consumers: 3 из 7** — B11, B06 Recovery, WU-only.
3. **Уникальных обязательных blocks: 0.** У B11/recovery/WU-only есть уникальная legacy-семантика, но она нужна только для сохранения старого исследования/отчётности, а не для текущей основной торговли. Её безопасная замена — immutable historical receipt плюс современные отдельные forward layers, а не перенос старого compute.
4. **После трёх миграций B06 timer можно полностью остановить: YES**, если canary докажет неизменность Strategy Ledger/Active Coverage и отсутствие references из health/report topology. Сейчас — `NO`.

## Ожидаемая экономия после полного вывода B06

- CPU: доказанные `167.530087 CPU-seconds/hour` (`≈4.65%` одного ядра в среднем, но burst растянут под quota).
- Диск: доказанный нижний предел `5.657847263 GB logical reads/hour`; реальный route выше из-за capped WU tails и малых JSON.
- RAM: устранение cgroup peak `500 MiB` и swap peak `121.1 MiB` во время hourly route.
- Фоновое окно: `1045.026 s/hour`, то есть примерно `17 min 25 s` ежечасной конкуренции.
- Outputs: прекратится рост примерно `200.4 MiB` текущего B06-family storage; существующие файлы не удалять.

Эти цифры относятся только к B06 route. Standalone Strategy Ledger и Active Coverage сохраняются и потому их собственная небольшая стоимость остаётся.

## Безопасная очередь следующего ремонта — максимум 3 шага

1. **Запечатать legacy evidence и перевести Strategy Ledger.** Создать immutable receipts для B06 Recovery/WU-only, сравнить hashes, trade groups, overlap и PnL до/после. Не смешивать их с Source Lead/Operational Edge.
2. **Убрать B11 из source-alignment dependency.** Читать ZGGG identity только из exact event-contract/source authority, провести двухдневный shadow canary и fail-closed comparison.
3. **Вывести замкнутую ветку и затем timer.** Архивировать Official Revision/WU-fast/B10/System E2E, удалить из route два доказанных embedded-дубля, проверить topology/health/paper-state; только затем отдельным изменением остановить `weather-b06-source-lag-shadow.timer`.

## Proof status

`PROVEN` для dependency graph, live consumers, duplicate standalone timers, aggregate runtime cost и отсутствия прямого B06-output consumer в основной Transition V2 цепочке.

`PARTIAL` только для per-analyzer CPU/RAM: текущая архитектура запускает все шаги одним systemd cgroup и не экспортирует индивидуальные счётчики. Для решения об архивировании это не блокирует вывод, потому что полная экономия измерена непосредственно на естественном hourly route.

