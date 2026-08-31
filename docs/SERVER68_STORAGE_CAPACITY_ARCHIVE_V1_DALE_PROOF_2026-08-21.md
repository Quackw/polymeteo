# Server68 Storage Capacity Archive v1 — Dale Proof

## Простой итог

Операционный storage-хвост устранён без удаления истории и без изменения
торговой модели. Использование файловой системы Server68 снизилось с
`84.205%` до `79.702%`; health-инвариант `storage_capacity` перешёл из
`NO_EVIDENCE / output_filesystem_capacity_warning` в
`PROVEN / output_filesystem_usage_below_warning_threshold`.

`PAPER_EVIDENCE_HEALTH` в целом остаётся `NEEDS_EVIDENCE`: это честный итог
незавершённых forward/official-close доказательств и недавней OOM-истории, а
не авария диска.

## Что изменено

- существующий verified gzip archive получил дополнительные закрытые targets:
  запечатанный missed-opportunity ledger, закрытые architecture observations,
  четыре legacy prefilter/census snapshot и три аварийные flip-paper копии;
- runtime и canonical manifests зарегистрировали один новый SHA архивного
  конфига;
- сегодняшние активные книги, active ledger, positions и state не архивировались;
- архиватор сохранил SHA-256, число строк, исходный размер, manifest/outbox и
  возможность восстановления.

## Доказательства

- первый apply: `14` файлов, `4,584,083,248` исходных байт,
  `4,183,630,303` освобождённых байт, `error_count=0`,
  `outbox_pending_count=0`;
- второй apply: `3` аварийные копии, `518,386,453` исходных байт,
  `486,124,876` освобождённых байт, `error_count=0`;
- restore canary 1: `observations_2026-08-12.jsonl`, `37,013,128` байт,
  `22,780` строк, SHA совпал;
- restore canary 2: legacy fee-v4 prefilter, `488,437,674` байт,
  `272,717` строк, SHA совпал;
- повторный dry-run: `candidate_count=0`, `error_count=0`,
  `outbox_pending_count=0`;
- runtime identity: `190/190 PROVEN`; source, `/etc`, identity и canonical SHA
  совпадают;
- targeted suite: `97 passed`;
- full suite: `5925 passed, 29 skipped, 180 subtests passed`.

## Dale Proof

### PROVEN

- storage warning устранён;
- все 17 горячих копий удалены только после создания и проверки
  восстанавливаемых архивов;
- два независимых restore canary совпали по SHA, строкам и размеру;
- idempotency доказана;
- failed systemd units: `0`; архивный, capture, health и freshness timers active;
- live/orders/risk/Telegram, bucket, sizing, TP, owner, positions и PnL не
  менялись.

### PARTIAL

- текущая дневная книга продолжает расти до UTC rollover. Таймер автоматически
  архивирует её после закрытия дня; warning может кратко вернуться, если рост
  превысит освобождённый headroom до следующего archive cycle.

### NO_EVIDENCE / UNPROVEN

- незакрытые official outcomes и profitability Transition V2;
- исчезновение исторических OOM-событий до истечения 24-часового окна.

### CONTRADICTED

- что `NEEDS_EVIDENCE` после ремонта означает аварийное состояние;
- что для освобождения места нужно удалить историю или остановить наблюдение.

## Backup и rollback

- backup: `/opt/weather-hunt/backups/journal-capacity-v1-20260821T1747Z`;
- вернуть три конфигурационных файла из backup;
- любой архив восстанавливается через
  `work/archive_closed_daily_journals.py --restore ... --destination ...`;
- затем повторить identity, archive и health canary.

