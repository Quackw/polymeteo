# Transition Trading V2 — Stage 0 baseline

Дата фиксации: 2026-08-21. Этот документ не активирует новую модель и не
изменяет существующие позиции, owner, sizing, TP, live, orders, risk или
Telegram.

## Исходная точка

- Worktree: `/Users/mac/.codex/worktrees/bf2b/polymeteo`.
- Branch: `codex/missed-ledger-projection-v1`.
- HEAD: `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`.
- Канонический runtime: `root@68.183.9.4:/opt/weather-hunt/new-chat`.
- Мастер-ТЗ: `docs/POLYMETEO_TRANSITION_TRADING_V2_MASTER_SPEC.md`.
- SHA-256 мастер-ТЗ:
  `ad15254275f49b26b4243346e62199777c0ea3f570df98286f1357a929ffeaf7`.
- ТЗ содержит пункты 0–152 без смысловых пропусков и дублей. Пункт 0 оформлен
  заголовком второго уровня, пункты 1–152 — первого уровня.

До Stage 0 worktree уже содержал большой согласованный dirty package. Он не
сбрасывался, не очищался и не переписывался.

## Recoverable snapshot

Локальная резервная копия:
`/private/tmp/polymeteo-transition-v2-stage0-20260821T080635Z`.

Она содержит:

- `git-status.txt` — полный список исходных изменений;
- `tracked-dirty.patch` — binary-safe patch tracked-файлов;
- `worktree-snapshot.tar.gz` — полный снимок worktree без `.git`.

SHA-256:

- patch: `96e8251e02a30558ae8cd1cf0fa9d51a3f549fbff76eab8e17346b1c8f1466e9`;
- snapshot: `490607e2d48b4cf4dc5560c1f9e379927d19874a3d7f4fdb7f4ac34a06edd90e`.

Rollback Stage 0: удалить только два новых документа V2 и восстановить
необходимые файлы из снимка. Runtime Stage 0 не менялся.

## Runtime baseline

- Orientation check: `ok`, роль `weather_hunt_runtime`.
- Основные timers source ladder, Edge Receipt, single owner и causal
  orchestrator: `active`.
- Topology: 105 active units, 101 `PROVEN`, 4 `NO_EVIDENCE`, 0 failed last run.
- Runtime audit ещё хранит 209 старых kernel OOM events за 24 часа; это
  исторический health-хвост, не изменение V2.
- Operator portfolio: 105 legacy experimental active positions, 2 strict active
  positions. Они не относятся к V2 и не будут переписаны.
- Live/orders/risk/Telegram по проверенным safety contracts выключены.

## Переиспользуемые контуры

| Задача V2 | Существующий контур |
|---|---|
| station/source identity | `weather_source_authority_audit_v1` |
| оперативные observations | WU fast current и atomic ladder |
| city context | City Passport / City DNA / peak timing |
| heating/reached evidence | fast causal heating и station max events |
| reached→next research | `reached_vs_next_calibration_shadow_v1` |
| bucket identity | `weather_reprice_selector_v2` и market contracts |
| causal execution book | temperature ladder books |
| receipt/journal | Edge Receipt и Canonical Event Ledger |
| economic ownership | single-owner lifecycle v2 |
| replacement | `owner_replacement_retry_v1` |
| paper execution/accounting | operator paper portfolio |
| exits | существующий TP25/50/90 lifecycle |
| official result | official weather closeouts |

Эти компоненты нельзя копировать в параллельные источники истины. Для V2 нужны
строгие adapters/contracts и отдельная cohort identity.

## Чего пока нет

- канонического `TRANSITION_TRADING_V2` contract/cohort;
- экономического запрета `EARLY_FORECAST_VALUE` только для новых V2 дней;
- causal dataset reached→next с доказанным training cutoff;
- versioned и calibrated `P(next)`, пригодной для economic gate;
- единого immutable Weather Decision Object;
- V2 candidate lifecycle с одним final verdict на generation;
- отдельного V2 accounting/reporting;
- двух canary и forward activation boundary.

## Test baseline

Targeted baseline по source/reached/selector/ledger/owner/operator/closeout и
control cases: `150 passed, 8 failed`.

Все восемь отказов имеют одну предшествующую причину:
`config/weather_reprice_selector_v2.json` отсутствует в этом worktree. Это
известный runtime-config fixture gap dirty baseline. Он не создан копированием
ТЗ и не должен маскироваться как дефект V2.

До экономической активации V2 требуется либо восстановить доказанный config из
канонического источника с identity audit, либо адаптировать тестовый контракт
без изменения selector semantics. Произвольный новый config запрещён.

## Freeze

До отдельной activation boundary:

- `TRANSITION_TRADING_V2` не имеет economic permission;
- `EARLY_FORECAST_VALUE` продолжает существующий legacy lifecycle;
- новые V2 thresholds не вводятся;
- legacy positions/PnL не меняются;
- server deployment отсутствует;
- control cases являются replay, а не V2 profit proof.

## Следующий безопасный этап

Создать локальный disabled-by-default контракт V2 и тесты его главных
инвариантов: отдельная cohort, отсутствие ранних economic entries, сохранность
legacy, отсутствие live/orders/risk/Telegram и нулевое влияние до canary.

