# POST_PEAK_UPPER_NO: read-only forensic audit

Дата проверки: 2026-08-26  
Канонический репозиторий: `/Users/mac/Projects/polymeteo`  
Проверенный Git target: branch `codex/time-to-peak-layer`, HEAD `18951cbb2e9988993cb0d1e92e6340e396abeec8`  
Runtime target: `68.183.9.4:/opt/weather-hunt/new-chat`, свежая проверка 2026-08-26 13:57 UTC  
Режим: read-only; модель, runtime, systemd, positions, paper-state, PnL и сделки не изменялись.

## 1. Итоговый вердикт

**Общий вердикт: PARTIAL.** История идеи, раннего thermal-core класса, отдельного frozen v11 и текущего runtime восстановлена. Но исходная предпосылка, что в архиве существуют одиннадцать последовательных версий именно `POST_PEAK_UPPER_NO`, **CONTRADICTED**.

Материальные выводы:

1. `post_peak_upper_NO` впервые появляется 2026-05-22 как неверсированный класс внутри Thermal Core, а не как V1.
2. V1–V10 — в основном версии общей `degree_transition` paper-модели. Они не являются десятью версиями NO-стратегии. V1–V9 выбирали разные ladder-роли; v10 максимизировал unfitted expected PnL среди `current YES/current NO/+1 YES/+2 YES`.
3. Отдельная стратегия `post_peak_upper_no_v11` действительно создана 2026-08-03 commit `b993e6a0`. Это первый явно versioned самостоятельный upper-NO контракт в этой нумерации.
4. Frozen v11 сейчас **не активен**: оба timer-а `disabled/inactive`, последние успешные циклы и файлы датированы 2026-08-17.
5. Frozen v11 имеет 10 settled positions, из которых 9 evidence-eligible: 9 wins / 0 losses, `+$0.010465`, без крупнейшего `+$0.008561`. Все девять — один market date, 2026-08-03; entry 0.998–0.999. Это не доказанная прибыльность и почти полностью terminal-price evidence.
6. HKO adapter существовал до v11 и затем был значительно расширен. Текущий active runtime корректно использует `market_station=settlement_station=HKO`; VHHH остаётся `nearby_aviation_reference`, `decision_influence=false`.
7. HKO 2026-08-26 не потерял paper entry из-за отсутствия HKO identity. В точном снимке 05:50 UTC были `current=28.6`, `running max=29.9`, `YES30 ask=0.60`, `NO30 ask=0.42`, но phase был `EXPECTED_PEAK_WINDOW`, verdict `HEATING_LIMITED`, поэтому причина была `post_peak_cooling_not_confirmed`. После p90, когда `AFTER_EXPECTED_WINDOW + COOLING_STARTED` стало доступно, NO30 уже стоил около 0.993.

## 2. Нормализованные claims и verdicts

| Claim | Verdict | Прямой сигнал |
|---|---|---|
| В репозитории есть отдельные POST_PEAK_UPPER_NO V1…V11 | **CONTRADICTED** | Git/source inventory: ранняя ветка не имела версий; standalone файл существует только для v11 |
| Идея NO после пика давно была в проекте | **PROVEN** | commit `100cf7c3`, 2026-05-22; `project_thermal_core.py` и `thermal_core_candidate_generator.py` |
| Standalone v11 реализован и paper-only | **PROVEN** | `core/post_peak_upper_no_v11.py`, builder/accountant/replay, safety fields, systemd sandbox |
| Frozen v11 сейчас активен | **CONTRADICTED** | server 68: timers `disabled`, `inactive`; latest/state last updated 2026-08-17 |
| Frozen v11 прибыльный | **UNPROVEN** | лишь 9 eligible closes, один день, +$0.010465, entry 0.998–0.999, gate 9/20 и 1/3 |
| HKO adapter отсутствовал 2026-08-26 | **CONTRADICTED** | exact atomic passport использовал HKO running max 29.9; VHHH context-only |
| HKO 42c entry был технически исполним | **PROVEN** | NO30 ask/bid 0.42/0.40, $1 fill complete, 2.38095238 shares |
| HKO 42c entry прошёл post-peak gate | **CONTRADICTED** | phase `EXPECTED_PEAK_WINDOW`, verdict `HEATING_LIMITED`, `post_peak_cooling_not_confirmed` |

## 3. Две разные истории, которые раньше смешивались

### 3.1. Ранняя Thermal Core ветка (май–июнь)

Это реальный предок идеи, но не V1–V10.

| Дата / commit | Что появилось | Гипотеза / guardrails |
|---|---|---|
| 2026-05-22 `100cf7c3` | `project_thermal_core.py`, candidate generator, paper simulator, live corridor | После `post_peak_stall` верхний сосед может быть переоценён; source conflict и missing max блокируют |
| 2026-05-23–24 | source watchdogs, topology bridge, pattern inventory, promotion/live-gap audits | Не считать красивую цену доказательством; требовать источник, bucket topology и quote path |
| 2026-05-24–25 | early-exit proof, position audit, cap sensitivity, entry-quality audit | Сформирован строгий price cap около `NO <= 0.08`; дорогие строки остаются research-only |
| 2026-05-27 | runner locks, opt-in live controls, strict/corridor checkpoints | Никакого implicit live; stale locks и timeout защищены; candidate generator opt-in |
| 2026-05-28 `3e04bb46` | early post-peak rows исключены из strict evidence | Строки до зрелого local-time window не считаются ecological evidence |
| 2026-05-29 | guarded micro-live arming, gold corridor, shape guard, trade verdict | Только `post_peak_upper_NO`, clean source, adjacent bucket shape, controlled cap; manual review, не auto-live |
| 2026-05-30 `64b610e2` | after-morning gate | Убраны ранние локальные входы |
| 2026-06-11–17 | predicates extracted, runner/report cleanup | Структурный hardening без нового доказанного edge |
| 2026-06-21–26 | NO paper conveyor/handoff | Старые rows явно названы trial/untrusted/after-fact; сделки не восстанавливались |

У этой ветки были TP/stop/timeout paper-механики и жёсткий дешёвый cap. Это отличается от frozen v11, который выбирает ровно +1 NO по weather-first контракту и учитывает hold-to-settlement.

### 3.2. Degree-transition V1–V10 и standalone v11

Нумерация V1–V10 принадлежит более широкой модели. Поэтому поля «условия входа/выхода/source requirements» ниже описывают фактическую версию общей модели и отдельно отмечают отношение к upper-NO.

| Версия | Появление / identity | Что изменилось и проверялось | Результат и отношение к POST_PEAK_UPPER_NO |
|---|---|---|---|
| V1 | 2026-07-23 13:23 UTC, `degree_transition_prospective` | Current bucket + следующие две реальные ladder ступени; native F ranges; executable ask/bid; replacement, TP25, 25/75, hold; one active per ICAO; 6/6 replay controls | 47 entries, 0 closes на launch. Не отдельная NO-стратегия |
| V2 | 2026-07-24 04:38 UTC, `degree_transition_price_guard_v2` | Чистый price-guard cohort restart | 34 entries, 0 closes. Отдельного POST_PEAK контракта нет; точный delta от V1 в canonical Git не доказан |
| V3 | 2026-07-24 05:27 UTC, `degree_transition_price_guard_v3` | Усиленный price guard/evidence gate; linear fee `1%` | 69 entries, 23 internal closes, но 0 independent official closes. Superseded из-за неверной fee model |
| V4 | 2026-07-24 14:13 UTC, commit `32e0afcd` | Правильная weather taker fee: `shares × 0.05 × p × (1-p)`; $1 stake; settlement без fake exit fee | 241 entries/237 lifecycle closes, 0 official independent, PnL claim 0. Не upper-NO |
| V5 | 2026-07-30 14:19 UTC, `degree_transition_fee_v5` | Clean cohort restart после reconciliation/evidence проблем | 26 entries, 0 closes. Нет доказательства новой торговой гипотезы или отдельного NO rule |
| V6 | 2026-07-30 14:44 UTC, `degree_transition_fee_v6` | Ещё один evidence/passport cohort restart | 24 entries, 0 closes. Точный formula delta от V5 в canonical docs **UNPROVEN** |
| V7 | 2026-07-30 14:48 UTC, frozen 15:51 UTC | Frozen adapter/contract hashes, immutable entry passports, reconciliation | 119 entries, 59 lifecycle closes; 5 official closes/1 day. Hold `+$1.476907`, но без крупнейшего `-$1.832419`; gate не пройден |
| V8 | 2026-07-31 21:01 UTC, doc freeze | Clean frozen cohort, four comparison tracks, real bid/ask/depth/spread/age, 1 position per city/date | 14 entries, 0 closes. Позже найден evidence defect: alternative books не сохраняли absolute `captured_at_utc` |
| V9 | 2026-07-31 21:39 UTC, commit `c7c42cde` | Добавлен absolute timestamp каждой comparison quote; frozen hashes | На 2026-08-26: 352 entries, 341 lifecycle closes, 229 official/26 days, decision `reject`; hold `-$148.689580`, TP25 `-$122.794974`, 25/75 `-$142.215974` |
| V10 | 2026-08-02, commit `dbf364b7`; accounting `a81db73a` | Station-specific source contract, atomic 4-role books; выбор `best_executable_expected_pnl_after_entry_costs` из current YES/current NO/+1 YES/+2 YES | 26 complete official closes: 0/26, `-$27.278540`; unfitted probability и cheap asks давали неправильный degree. Quarantined commit `4bdc01ad`. Не POST_PEAK_UPPER_NO |
| V11 | 2026-08-03, commit `b993e6a0` | Новый отдельный weather-first `+1 NO`; price не выбирает degree; atomic 5-role capture; HKO epoch; post-peak/cooling/reheat guards; $1 book execution; first ready station/date frozen | 10 settled, 9 eligible, 9/0, `+$0.010465`, один день; gate 9/20 и 1/3. Profitability **UNPROVEN**; runtime frozen/inactive |

V5 и V6 — наиболее слабое место реконструкции: server state доказывает отдельные cohort timestamps и counts, но canonical docs не описывают отдельные торговые гипотезы. Их нельзя честно превратить в «версии NO-логики».

## 4. Frozen v11: текущая логика

### Inputs

- `outputs/temperature_ladder_books/latest.json`;
- `outputs/peak_timing_shadow_v2/state.json`;
- для accounting: v11 board, pair settlement cache и official weather closeouts.

### Роли рынка

- `current_yes`;
- `current_no`;
- `higher_step_1_yes`;
- `higher_step_2_yes`;
- `higher_step_1_no` — единственная денежная роль v11.

### Вход

1. Все строки принадлежат одному `capture_generation_id`.
2. Источник date-aligned и содержит `market_running_daily_max_c`.
3. Bucket определяется source maximum + native bucket rule; цена degree не выбирает.
4. Timing известен не позже book capture.
5. Phase `AFTER_EXPECTED_WINDOW`, watch state post-window/daily review, verdict `COOLING_STARTED`.
6. Active reheating markers отсутствуют.
7. Для HKO `hko_day_epoch.source_day_epoch_confirmed=true`, а decision max совпадает с contract max.
8. +1 NO имеет executable $1 ask и реальный bid-depth для немедленного exit observation.

### Выход и accounting

- В момент входа сохраняются immediate bid-exit economics и settlement-win payoff.
- Forward accountant открывает только первую complete paper-position на settlement station/date.
- Основная PnL оценка — hold to official/exchange-confirmed settlement после entry costs.
- Dynamic TP/stop/timeout policy в standalone v11 отсутствует.
- Acceptance: 20 new official closes, 3 independent dates, positive PnL, positive without largest winner и superiority против всех фиксированных roles на одинаковом cohort.

### Guardrails

- paper/shadow only;
- orders/Telegram/live/risk false;
- one position per settlement station/date;
- version manifest + hashes;
- no hard price filter;
- no market probability in selection;
- every incomplete case retained as observation-only.

## 5. Runtime v11 на 2026-08-26

### Состояние

| Surface | Fresh observation |
|---|---|
| shadow timer | `disabled`, `inactive` |
| forward timer | `disabled`, `inactive` |
| last shadow service | success, 2026-08-17 07:58 UTC |
| last forward service | success, 2026-08-17 07:54 UTC |
| latest board | 80 cases, 1,760 observations, 0 ready, 0 selections |
| forward state | 0 active, 10 settled, 9 eligible complete passports |
| version mismatch generations | 3,864 of 3,971 observed generations |

Последний v11 board не только stale: все 80 cases получили `peak_timing_future_leakage`; 68 ещё не достигли post-peak review, 67 были не after-window, 59 без cooling, 31 без running max/+1 NO. Точная причина, кем и почему timers были disabled 17 августа, в Git и доступном journal не зафиксирована — **UNPROVEN**. Факт inactive/disabled доказан.

### Результат

- 10 settled positions, все 2026-08-03;
- 9 complete/evidence-eligible;
- selected +1 NO: 9 wins / 0 losses, `+$0.010465`;
- largest winner `$0.001904`; without largest `+$0.008561`;
- entries: 0.998–0.999 (одна partial EDDM 0.993 исключена из gate);
- comparison same cohort: current NO `-$9.402980`; current YES `+$1.680719` на 8 executable; +1 YES `-$9.445900`; +2 YES `-$9.448340`.

Это доказывает правильность terminal direction на одном дне, но не экономически значимый ранний entry edge. Концентрация 100% на одной дате и почти-settled prices не позволяет продвигать стратегию.

## 6. HKO 2026-08-26: точная реконструкция

### 05:50:50 UTC — привлекательная цена

Atomic generation `cf915619-6d4e-4b5f-b667-b459a20bc506`:

- settlement/market source: HKO Regional Weather;
- HKO current 28.6°C;
- HKO running max 29.9°C;
- VHHH — nearby aviation context only;
- YES30 best ask/bid: 0.60 / 0.58;
- NO30 best ask/bid: 0.42 / 0.40;
- $1 NO fill: complete, 2.38095238 shares;
- spread: 0.02;
- phase: `EXPECTED_PEAK_WINDOW`;
- fifth-layer verdict: `HEATING_LIMITED`;
- strategy observation: `NO_EVIDENCE`, reason `post_peak_cooling_not_confirmed`.

При цене 0.42 source identity и book execution были доступны. Не был доказан именно post-peak timing/cooling contract.

### После p90 — доказательство пришло поздно

HKO p90 был 08:41 UTC. Первый journal row с `POST_PEAK_UPPER_NO=OBSERVED` появился 08:49 UTC:

- HKO current 28.9°C;
- HKO running max 29.9°C;
- phase `AFTER_EXPECTED_WINDOW`;
- verdict `COOLING_STARTED`;
- NO30 ask/bid около 0.993 / 0.960.

К этому моменту экономический edge почти полностью исчез. Позже ask дошёл до отсутствующего/terminal book, а YES30 приблизился к 0.001.

### Source identity и существующие HKO решения

HKO-specific contract существовал до v11:

- `core/market_source_passports.py`: HKO market/settlement/physical station, VHHH nearby only;
- `core/weather_market_source_contract.py`: HKO mapping;
- `work/fetch_hko_official_temperature.py`: current/raw/derived/final fields;
- `work/hko_source_roles.py`: source-role normalization;
- 2026-08-01 `ba55013d`: HKO source contract repair;
- 2026-08-03 `85a05839`: local-day rollover repair and guarded `hko_day_epoch`;
- v11 lines 447–457: requires confirmed HKO source-day epoch;
- active airport layer explicitly prevents VHHH from setting HKO maximum and uses `hko_running_max_context` for upper-NO risk.

Поэтому создавать ещё один HKO adapter повторно не нужно.

## 7. Historical/shadow/paper evidence и его качество

### Legacy Thermal Core reports

Снимки противоречат друг другу, потому что это разные даты, subsets и exit classifications:

| Report/snapshot | Stored result | Почему нельзя считать standalone v11 proof |
|---|---|---|
| upper-NO entry quality, 2026-05-25 | raw 44, 39/5; cap<=0.08: 18/0; post-peak subset 7/0, +$583.35 | legacy/after-fact rows, другой executor/exit contract |
| cap sensitivity, 2026-05-25 | raw 44, 42/2; cap<=0.08: 18/0, +$994.2944 | результат зависит от late/cheap entries и старой closeout classification |
| strict readiness | raw post-peak 32, 29/3; strict fresh 28, 25/3; cap strict fresh 7/0 | hard blocker: 7<8; stale quote issues |
| branch instruction | raw ~61/8; strict cap ecological ~15/0 | ориентир branch handoff, не frozen causal cohort |
| strategy evolution lab | `bucket_flip_upper_NO` 3/39, -$21.3033 | соседний bucket-flip класс; смешивать с post-peak нельзя |

Legacy reports сами предупреждают, что late target/stop exits, stale quote snapshots, early local-time rows и after-fact rows раздували scoreboard. Старые красивые PnL не проходят causal/frozen passport standard v11.

### Frozen v11 control/replay

- Initial archive replay: 35,426 generations / 572,961 observations.
- Первый replay нашёл ложный HKO Aug 2 profit из rollover-contaminated 28.9°C max.
- После HKO epoch guard: 0 monetary positions; observations сохранены.
- Пять Aug3/Aug4 causal replay cases: v11 не открыл позиции.
- Последний frozen state: 9 eligible official closes, один day only.

## 8. Известные провалы и ограничения

1. Legacy NO scoreboard не causal и не version-frozen.
2. V10 — подтверждённый провал unfitted probability selector; его нельзя переименовывать в историю NO-стратегии.
3. V11 не имеет hard price cap. Поэтому его forward cohort открыл terminal NO по 0.998–0.999; направления верны, но payoff почти нулевой.
4. V11 cohort сконцентрирован на одном market date.
5. V11 timers inactive; новые Aug 26 события он не читал.
6. Последний v11 board имеет systematic timing future leakage 80/80.
7. Active airport layer наблюдает POST_PEAK_UPPER_NO, но его current risk diagnostic прямо говорит `post_peak_next_degree_cross_probability_not_calibrated`.
8. HKO case показывает timing/price race: safe late proof пришёл после repricing.
9. В HKO VHHH иногда уже печатал 30–31°C, но это не settlement source и правильно не влияло на HKO max.
10. Нельзя восстанавливать missed trade задним числом: в 05:50 не был выполнен frozen post-peak contract.

## 9. Что уже решено и не надо делать повторно

- Не создавать новый общий NO strategy: класс и standalone v11 уже существуют.
- Не создавать новый HKO/VHHH mapping: HKO-specific adapter и rollover epoch уже реализованы.
- Не разрешать VHHH определять HKO settlement bucket.
- Не использовать price для выбора degree.
- Не смешивать старые versions/cohorts в additive PnL.
- Не засчитывать replay/after-fact/late rows как forward proof.
- Не ослаблять post-peak gate на основании одного удачного графика.
- Не resurrect v10 unfitted selector.
- Не включать live/Telegram/orders ради сбора доказательств.

## 10. Минимальный следующий эксперимент

**Не ремонт HKO adapter и не restart frozen v11.** Минимальная полезная работа — отдельный read-only/frozen forward timing-price experiment поверх уже активного atomic journal:

1. На каждом station/date фиксировать первый момент каждого causal state: `HEATING_LIMITED`, `COOLING_STARTED`, `AFTER_EXPECTED_WINDOW`, и первую их устойчивую комбинацию.
2. Для +1 NO сохранять synchronized ask/bid/depth в эти моменты и через 5/10/20/30 минут.
3. Измерять `safe-proof delay`, price decay и позднее достижение +1 degree.
4. Отдельно считать HKO, но использовать существующий HKO running-max/epoch contract.
5. Никаких paper positions задним числом; новый cohort начинается только после freeze hash/time.
6. Решение о более раннем gate принимать лишь после нескольких независимых dates и calibrated late-cross probability. До этого current `POST_PEAK_LATE_CROSS = NO_EVIDENCE` должен остаться.

Если experiment покажет, что causal cooling evidence систематически приходит после полного repricing, стратегию следует не «чинить», а признать неисполняемой в текущем горизонте. Если найдётся повторяемый безопасный pre-p90 precursor, он должен стать новой отдельно versioned hypothesis, а не тихой правкой frozen v11.

## 11. Файлы и артефакты

### Owning code/runtime

- `core/post_peak_upper_no_v11.py`
- `work/build_post_peak_upper_no_v11_shadow.py`
- `work/account_post_peak_upper_no_v11_forward.py`
- `work/replay_post_peak_upper_no_v11.py`
- `deploy/systemd/weather-post-peak-upper-no-v11-shadow.{service,timer}`
- `deploy/systemd/weather-post-peak-upper-no-v11-forward.{service,timer}`
- `work/compare_v11_v12_causal.py`
- `core/project_paper_master_ledger.py`
- `work/build_project_paper_master_ledger.py`

### Current successor/consumer

- `core/airport_degree_transition_shadow_v1.py`
- `work/build_airport_degree_transition_shadow_v1.py`
- `work/capture_temperature_ladder_books.py`
- `core/market_source_passports.py`
- `core/weather_market_source_contract.py`
- `work/fetch_hko_official_temperature.py`
- `work/hko_source_roles.py`
- `work/build_official_weather_closeouts.py`

### Primary docs/handoffs/control cases

- `docs/POST_PEAK_UPPER_NO_V11_IMPLEMENTATION_2026-08-03.md`
- `docs/CURRENT_TASK_HANDOFF_2026-07-29.md`
- `docs/HANDOFF_CURRENT.md`
- `docs/DEGREE_TRANSITION_PROSPECTIVE_SHADOW_LAUNCH_2026-07-23.md`
- `docs/DEGREE_TRANSITION_FEE_V4_2026-07-24.md`
- `docs/DEGREE_TRANSITION_FEE_V8_FREEZE_2026-07-31.md`
- `docs/DEGREE_TRANSITION_FEE_V9_FREEZE_2026-08-01.md`
- `docs/V10_PAPER_REPAIR_IMPLEMENTATION_2026-08-02.md`
- `docs/V10_FORWARD_RESULTS_2026-08-03.md`
- `docs/V10_QUARANTINE_HKO_ROLLOVER_REPAIR_2026-08-03.md`
- `docs/PROJECT_PAPER_ACCOUNTING_V1_2026-08-03.md`
- `docs/RUNTIME_TOPOLOGY_CONSOLIDATION_2026-08-05.md`
- `docs/reports/AUG3_AUG4_FIVE_CASE_CAUSAL_REPLAY_2026-08-04.md`
- `reports/analysis/post_peak_upper_no_branch_instruction.md`
- `reports/analysis/post_peak_upper_NO_strict_readiness.{json,csv,md}`
- `reports/analysis/thermal_core_post_peak_upper_no_live_readiness_audit.{json,csv,md}`
- `reports/analysis/thermal_core_upper_no_{position_audit,entry_quality_audit,cap_sensitivity_audit,shadow_integrity_audit,early_exit_monitor,micro_live_review_package,micro_live_corridor}.*`
- `docs/control_cases/SHENZHEN_2026-08-12_36C_PERSISTENT_VALUE_REPRICE.md`

### Tests

- `tests/test_post_peak_upper_no_v11.py`
- `tests/test_post_peak_upper_no_v11_systemd.py`
- `tests/test_project_paper_master_ledger.py`
- `tests/test_project_paper_accounting_systemd.py`
- `tests/test_official_closeout_systemd.py`
- `tests/test_airport_degree_transition_shadow_v1.py`
- `tests/test_market_source_passports.py`
- `tests/test_weather_market_source_contract_alignment.py`
- thermal-core test family matching `tests/test_thermal_core_*upper_no*`, `test_thermal_core_candidate_generator.py`, `test_thermal_core_live_corridor*.py`.

Полный inventory воспроизводится командой:

```bash
rg -l -i --hidden --glob '!**/.git/**' 'POST_PEAK_UPPER_NO|post_peak_upper_no' /Users/mac/Projects/polymeteo
```

## 12. Проверки

- Git history: `git log --all`, `-S`, `-G` по label, v11 и degree-transition paths.
- Local source/docs/tests/reports inventory через `rg`.
- Fresh server 68 systemd status, file mtimes, v11 board/state/report, active airport latest/state/journal.
- Exact HKO atomic generations 05:50–06:00 UTC и первый observed post-peak generation после p90.
- Targeted local tests: `32 passed in 0.48s` (`test_post_peak_upper_no_v11`, systemd contract, market-source passport/alignment).
- Первая попытка системным Python 3.14 не прошла: `pytest` отсутствовал; повтор выполнен `/Users/mac/miniforge3/bin/python3`.

Coverage boundary: сервер 174 не менялся и не требовался для решающего HKO/v11 сигнала. Причина ручного disable v11 timers не найдена в доступных Git/systemd journals. V5/V6 торговой formula delta не документирован достаточно, поэтому не выдуман.
