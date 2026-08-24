# Dale Proof: целостность канонической замены v1

Дата проверки: 2026-08-21.

## Простой итог

Перед наблюдением 21 августа в существующий single-owner lifecycle добавлена
не влияющая на решение квитанция замены. Она связывает старую и новую корзины,
проверяет их стаканы, generation, causal clock и стабильную identity попытки.
Существующий retry `WAITING_OWNER_REPLACEMENT` сохранён: отсутствие честного
exit bid/depth не превращается в отказ и проверяется повторно.

Это не новая модель и не новый фильтр. Формула прогрева, remaining heat,
exact-next, сторона YES/NO, sizing, TP и действующая cohort не менялись.

## PROVEN

- `decision_influence=false`, `fail_open_for_paper_entry=true`, `paper_only=true`,
  `shadow_only=true` записаны в квитанции.
- Повторный расчёт даёт стабильный `replacement_attempt_id`.
- Видимы missing/invalid/crossed book, token mismatch, generation mismatch и
  неполные либо перевёрнутые causal timestamps.
- Два синтетических server canary прошли: корректная пара дала
  `PAIRED_BOOKS_PROVEN`; crossed old book дал `INVALID_BOOK_CROSSED` без
  полномочий влиять на решение.
- Два production canary завершились успешно. До и после осталось 42 receipt,
  18 positions и 18 accepted; identity позиций и решения не изменились.
- Runtime code identity после синхронизации manifest: 394/394 `PROVEN`.
- Ключевые timers источника, ladder, Edge Receipt и single owner активны.
- Узкие тесты нового слоя: 9 passed. Соседние smoke: 40 passed и 256 passed.
- Live, orders, risk и Telegram не включались.

## PARTIAL

- Естественной замены после новой boundary пока не произошло. Поэтому работа
  квитанции на настоящей replacement-попытке ещё не доказана.
- Полный targeted запуск: 77 passed, 12 failed. Все 12 относятся к уже
  известному отсутствующему `config/weather_execution_entry_lab_v1.json`, а не
  к новой квитанции.

## NO_EVIDENCE / UNPROVEN

- Не доказано, что ремонт повышает прибыль или число успешных входов.
- Не доказан честный realized TP новой замены до первой естественной попытки.

## CONTRADICTED

- Общий health server68 не зелёный: старый
  `weather-causal-transaction-orchestrator-v1.service` имеет timeout и OOM в
  24-часовом окне. Это существовавший отдельный health-хвост, не вызванный
  сегодняшней заменой.
- Deadman честно предупреждает о темпе роста дневных ladder journals: фактический
  диск около 79.7%, прогноз к UTC-полуночи около 89.5% при warning 88% и critical
  92%. Ничего не удалялось.

## Boundary, backup и rollback

- Boundary: `server68-canonical-replacement-causal-integrity-v1-20260821T0443Z`.
- Backup: `/opt/weather-hunt/backups/canonical-replacement-causal-integrity-v1-20260821T0448Z`.
- Rollback: вернуть из backup два Python-файла и оба runtime manifest, затем
  выполнить identity/topology audit и один canary single-owner lifecycle.

## Значение для входов, выходов и прибыли

Число входов, выбор корзины и sizing намеренно не изменились. Улучшилась
доказуемость: при следующей замене будет видно, существовали ли одновременно
исполнимый выход из старой корзины и исполнимый вход в новую. Это позволит
отделить ошибку модели от потери causal book или задержки исполнения, но само по
себе не является доказательством прибыли.
