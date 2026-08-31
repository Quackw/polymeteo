# Source First-Seen Trigger Canonical Owner + Dedup V1 — 2026-08-23

## Простой итог

Первое естественное событие после прежней границы, `UUWW 22→23°C`, доказало
задержку около `10m40s` от первого получения источника до запуска причинного
сбора. Причина была не в погодной формуле и не в Transition V2: свежая запись
Server174 сравнивалась с устаревшим общим health-снимком Server68. Дополнительно
одно и то же source observation могло повторно запустить тяжёлый ladder, пока
первый запуск ещё выполнялся.

## Что исправлено

- Source observation и first-seen читаются у канонического владельца
  Server174.
- Общий health-снимок Server68 больше не блокирует точное событие одного
  города только из-за устаревшего постороннего города. При наличии health-row
  сохраняется строгая проверка station-day; source station, observation ID,
  first-seen clock, timezone/local date и canonical ladder high-water всё ещё
  проверяются без fallback.
- Перед тяжёлым ladder введён bounded persistent claim по
  `station|local_date|source_observation_id`. Одно source observation может
  запустить его только один раз.
- Downstream latency теперь сохраняет времена уже exact-matched atomic book
  даже при `PAIRED_PROBABILITY_RECEIPT_INVALID`. Отклонение признаков модели не
  стирает доказанный стакан.

## Что доказано

- Atomic bundle UUWW содержал точный причинный стакан; downstream подтвердил
  `ATOMIC_CAUSAL_BOOK_EXACT_MATCH` и `market_adapter_no_fallback=true`.
- Регрессионный тест доказывает, что отклонённая probability receipt сохраняет
  exact atomic `book_requested/book_received` clocks и не превращается в
  ложный `LATENCY_CLOCKS_MISSING`.
- После финальной trigger boundary три автоматических минутных прохода
  завершились безопасным skip с точными причинами; прежнего
  `executor_health_identity_mismatch` больше нет.
- Edge worker после своей границы завершился успешно, добавил `0` строк без
  новых данных и доказал byte-identical owner/portfolio/risk state.
- Trading mutations: `0`.

## Activation boundaries

- Trigger/identity/dedup:
  `SOURCE_FIRST_SEEN_TRIGGER_CANONICAL_OWNER_DEDUP_V1_20260823T154638Z`.
- Latency reporting:
  `TRANSITION_LATENCY_CAUSAL_BOOK_REPORT_V1_20260823T154408Z`.

Два независимых runtime-изменения имеют разные границы.

## Tests

- Targeted trigger/market/latency scope: `33 passed`.
- Full suite: `6084 passed, 29 skipped, 180 subtests`, один прежний broad
  runtime-closure hash failure большого намеренно dirty package.
- Server compile и `systemd-analyze verify`: passed.

## Forward gate

Natural forward canary после новых границ: `0/2`.

Случай UUWW, который обнаружил дефект, остаётся диагностическим и не
переписывается как успех. Требуются два новых независимых station-day с полной
цепочкой `first seen → trigger → atomic book → Transition V2 → edge` и общей
задержкой не более пяти минут.

## Safety и rollback

- Не менялись погода, FULL/SIMPLIFIED, exact-next, thresholds, sizing, TP,
  owner, positions, cohort и PnL accounting.
- Live, orders, risk и Telegram остаются выключенными.
- Trigger backup:
  `/opt/weather-hunt/backups/source-first-seen-trigger-identity-dedup-v1-20260823T154308Z`.
- Latency backup:
  `/opt/weather-hunt/backups/transition-latency-causal-book-report-v1-20260823T154308Z`.

Откат выполняется раздельно: восстанавливается только соответствующий script,
unit/boundary и два runtime manifest из его backup.
