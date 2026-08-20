# Edge Receipt v1 — Dale Proof

Проверка выполнена тем же агентом, который делал реализацию; это прямая воспроизводимая проверка, но не независимый внешний аудит.

## Простой итог

Edge Receipt v1 установлен как отдельный пассивный наблюдатель после canonical owner. Он не является входом ни для proposal board, ни для owner, ни для execution. Ошибка receipt видна, но paper lifecycle продолжает работу.

Stage 1 принят на двух natural signal canary после границы `2026-08-20T07:25:54.632622+00:00`. Stage 2 не начинался.

## Что изменено

- Добавлен контракт `config/edge_receipt_v1.json`.
- Добавлен worker `work/build_edge_receipt_v1.py`.
- Добавлены отдельные service/path/timer и собственный output scope.
- Хранение: append-only `journal_YYYY-MM-DD.jsonl`, компактный `state.json`, воспроизводимые `latest.json`, `latest.md`, `health.json`.
- История до границы получает `HISTORICAL_DIAGNOSTIC` и `eligible_for_profit_proof=false`.
- Новые дни authority без canonical signal получают `NO_SIGNAL_CONTROL` и не создают позицию.
- Каждый signal candidate получает один из статусов: `ENTRY`, `WAITING`, `REJECTED`, `EXPIRED`, `OBSERVATION_ONLY`, `RECEIPT_ERROR`.
- Исполнимый reprice/TP учитывается только при наличии полного bid depth для всех shares.

## Что намеренно не менялось

Git diff от frozen HEAD `5d99b26d` не содержит изменений в:

- `config/single_owner_lifecycle_v2.json`;
- `work/build_single_owner_lifecycle_v2.py`;
- `config/exact_bucket_boundary_remaining_heat_v1.json`;
- `work/build_exact_bucket_boundary_remaining_heat_v1.py`;
- `core/paper_execution_engine_v1.py`.

Не менялись formula, remaining heat, exact-next, bucket selection, authority, sizing, owner и TP25/50/90. Новые ценовые/вероятностные фильтры не добавлены.

## Проверки

- Edge targeted: `12 passed`.
- Runtime identity/topology targeted: `52 passed`.
- Полный suite: `6171 passed, 29 skipped, 180 subtests`.
- Повторный production-input canary: сначала 83 events, затем 0 events.
- Искусственный fail-open canary: сломанный owner JSON создал `RECEIPT_ERROR`, процесс завершился без блокировки paper, owner SHA-256 до/после одинаковый: `c7c5865632158c3fb8268d50bb43a5caf8a6a7775e8bd96344ca671853c693f0`.
- Два natural no-signal controls: KMIA 2026-08-21 и MPMG 2026-08-20.
- Два natural signal canary: OEJN 38 YES (`07:26:26 UTC`) и FACT 16 YES (`07:29:07 UTC`). Оба получили `WAITING_SETTLEMENT_AUTHORITY`; это та же причина proposal board, не новый Edge-фильтр.
- Два принудительных повторных Edge-запуска оставили по одному journal event на каждый natural signal receipt: `1 → 1`, дублей нет.

## Dale Proof — атомарные утверждения

### PROVEN

1. **Edge Receipt не является входом owner.**
   - Сигнал: owner service/code не содержит `edge_receipt_v1`; Edge service имеет только `After=`, без `Requires=`; Edge пишет только в собственный output scope.

2. **Ошибка receipt не блокирует paper lifecycle.**
   - Сигнал: production-server fail canary сохранил owner SHA-256 и создал видимый `RECEIPT_ERROR` с `paper_entry_blocked=false`.

3. **Новых фильтров нет.**
   - Сигнал: контракт содержит только safety/state limits/statuses; frozen selector/owner/execution files не изменены; тест запрещает price/probability/entry filters.

4. **Повторный запуск идемпотентен.**
   - Сигнал: production-input replay дал 83 события при инициализации и 0 на неизменном повторе; отдельный unit test проверяет одно обновление outcome и затем 0 дублей.

5. **График без bid depth не становится исполнимым TP.**
   - Сигнал: 4 shares bid depth при требуемых 5 не создают reprice; полный ladder создаёт `PROVEN_BID_DEPTH` и VWAP.

6. **История не становится forward-прибылью.**
   - Сигнал: 83 начальные строки импортированы как historical, forward=0 на boundary.

7. **Runtime code identity восстановлен.**
   - Сигнал: `PROVEN 374/374`, canonical mismatch=0, not registered=0.

8. **Каждый новый natural signal после boundary получил receipt.**
   - Сигнал: новых signal cards = 2, forward receipts = 2; OEJN и FACT имеют station/date/slug, signal/book generation, token, weather state, exact-next selection, causal book и видимый статус.

9. **Два natural signal canary прошли без скрытого входа или потери.**
   - Сигнал: OEJN и FACT получили `WAITING_SETTLEMENT_AUTHORITY`; authority generation честно null, потому что authority ещё не подтверждена. Edge не превратил WAITING ни в ENTRY, ни в REJECTED.

### PARTIAL

1. **Общий runtime health.**
   - Свежие запуски успешны и новых OOM после P0 boundary нет, но 24-часовое окно сохраняет старые 40 OOM, поэтому topology честно `NO_EVIDENCE`.

2. **Forward outcome после ENTRY.**
   - Оба natural canary пока WAITING authority, поэтому их lead time/MFE/MAE/TP ещё не существуют. Это отсутствие рыночного исхода, а не потеря receipt.

### NO_EVIDENCE / UNPROVEN

- Edge lead time/MFE/MAE на новой forward-сделке: оба natural signals пока не стали ENTRY.
- Улучшение прибыли: Edge ничего не меняет в торговом решении; official closes всё ещё 4/20.
- Семь последовательных дней без критического разрыва: период не прошёл.

### CONTRADICTED

- Нет противоречащих сигналов в пределах Stage 1 contract.

## Runtime health

- RAM: около 2.5 GiB available из 3.8 GiB.
- Swap: около 70 MiB / 2 GiB.
- Disk: 74%, 21 GiB available.
- Edge path/timer: active.
- Edge last result: success, receipt errors в canonical Edge state: 0.
- Live/orders/risk/Telegram: выключены.

## Boundary и rollback

- Edge cohort boundary: `2026-08-20T07:25:54.632622+00:00`.
- Backup: `/opt/weather-hunt/backups/edge-receipt-v1-20260820T072135Z`.
- Нулевая forward-версия до outcome enrichment сохранена в `pre-outcome-enrichment-zero-forward` внутри backup.
- Rollback: остановить/disable только `weather-edge-receipt-v1.path` и `.timer`, остановить service, архивировать текущий Edge output, вернуть файлы/реестры из backup. Owner и позиции откатывать не требуется, потому что Edge их не пишет.

## Влияние на входы, выходы и прибыль

- Количество paper-входов: не меняется.
- Выбор корзины: не меняется; `price_used_for_selection=false` записывается как инвариант.
- Исполнение и sizing: не меняются; receipt только копирует causal book/owner fill.
- TP: не меняется; receipt отдельно доказывает bid depth.
- Прибыль: не увеличивается автоматически; становится честнее доказательство, где был исполнимый вход/reprice/TP и где данных не было.

## Следующий безопасный шаг

Оставить Stage 1 включённым и продолжать forward-наблюдение. Stage 2 начинать только отдельным следующим этапом после этой остановки; не совмещать его boundary с Edge Receipt.
