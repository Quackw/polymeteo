# Transition V2 natural paper bridge — runtime prepared

## Простой итог

Мост установлен на Server68, но экономически выключен. Он читает новые
доказанные Canary 1 cards и пишет только собственные state/receipts/report.
Owner, позиции и paper-entry не создаются. До отдельной activation boundary
включение одной естественной paper-сделки запрещено контрактом.

## Что доказано

- Репозиторный и установленный контракт: `PREPARED_DISABLED`.
- Baseline до установки: `647` card IDs.
- После установки обработано `16` новых card IDs; owners `0`, positions `0`,
  entries `0`, live mutations `0`.
- Два disabled server canary не создали экономических изменений.
- Runtime topology: `111/111 PROVEN`; canonical entrypoints:
  `120 matched`, `0 unregistered`, `0 hash mismatch`.
- Runtime code identity: `PROVEN`; `systemctl --failed` пуст.
- Server68: disk `72%`, available RAM около `3.0 GiB`, swap `60 MiB/2 GiB`.
- Targeted tests: `36 passed`; полный suite: `6120 passed`, `29 skipped`,
  `180 subtests`, failures `0`.

## Найденный и закрытый технический разрыв

После установки строгий мост честно отверг первые новые карточки с
`CAUSAL_BOOK_IDENTITY_MISMATCH`. Причина оказалась не в погоде и не в
торговом фильтре: Server68 строил cards старой версией
`core/transition_canary_readiness_v2.py`. Старый runtime не дублировал
`token_id` в book evidence и `book_hash` в exact-next evidence, хотя текущий
Git и мост уже требовали их сквозного совпадения.

На Server68 установлена ровно текущая Git-версия builder, сохраняющая:

`station + local_date + generation + token + book_hash`.

Добавлен regression test, который требует равенства token, generation и
book hash между exact-next и causal-book stages. Fallback на более поздний,
соседний или приблизительный стакан не добавлялся.

## Forward-проверка после ремонта

Первая новая естественная карточка после установки builder прошла строгую
identity-проверку и получила `ACTIVATION_DISABLED`. Это правильный результат:
карточка пригодна, но экономическое действие запрещено.

Счёт нового provenance canary: `1/2`. Две карточки переходного окна,
сформированные старым процессом, оставлены rejected и назад не переписаны.

## Health-регрессия и ремонт

При первой проверке обнаружен stale `.pyc`, скрывавший незарегистрированные
runtime roles. В source восстановлены существовавшие role markers и корректная
systemd семантика `ExecStart=` reset. После принудительной загрузки source:
topology `PROVEN`, `111/111`, проблемных rows `0`.

## Безопасность

- Formula, FULL/SIMPLIFIED, bucket, threshold, sizing, TP и owner не менялись.
- Действующая cohort, старые позиции и PnL не менялись и не смешивались.
- Live trading, real orders, production risk и Telegram decision influence
  остаются выключенными.
- Server174 не менялся.

## Backup и rollback

Backup:
`/opt/weather-hunt/backups/transition-v2-natural-paper-bridge-prepared-v1-20260824T151507Z/`.

Rollback: остановить и disable только bridge path/timer, вернуть три health
файла и Canary1 builder из backup, выполнить daemon-reload только если
возвращаются unit-файлы, затем повторить topology/identity health. Торговые
службы для rollback не нужны.

## Вердикт

`PARTIAL — RUNTIME_PREPARED_DISABLED, PROVENANCE_FORWARD_1_OF_2`.

Следующее действие: дождаться второй новой естественной карточки с
`ACTIVATION_DISABLED` и полным совпадением identity. Только после `2/2`
создавать отдельную single-natural-paper activation boundary. Multi-station
до полного жизненного цикла первой естественной paper-позиции запрещён.
