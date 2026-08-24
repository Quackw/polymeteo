# Causal Book Clock Precision v1 — Dale Proof — 2026-08-24

## Простой итог

Свежий atomic-стакан ошибочно получал статус `CAUSAL_MARKET_CLOCK_INVALID`,
потому что локальные часы запроса и получения обрезались до целой секунды,
а timestamp Polymarket сохранялся до миллисекунд. Это создавало ложный порядок
`snapshot > received`, хотя стакан был получен тем же запросом.

## Граница

- Boundary: `CAUSAL_BOOK_CLOCK_PRECISION_V1_20260824T072031Z`.
- Первый цикл с новым кодом начался `2026-08-24T07:20:31Z`.
- Backup: `/opt/weather-hunt/backups/causal-clock-precision-v1-20260824T071601Z`.
- Старые строки не переписаны.

## PROVEN

- Пакет LLBG request
  `05a2df62e8cea59bfbbc33a689ba3f77be47ff4c16e0b82301f6a32eca99478d`
  сохранил exact-next YES30 book timestamp `2026-08-24T06:32:52.242Z`,
  но client receive был обрезан до `2026-08-24T06:32:52.000Z`.
- Сборщик больше не удаляет microseconds у `request_started_at_utc`,
  `received_at_utc` и `captured_at_utc`.
- Первый post-boundary ladder snapshot сохранил полные часы, например
  request `07:20:43.736393Z`, receive `07:20:46.266774Z`.
- Targeted suite: `78 passed` до manifest freeze; после freeze связанный scope
  остаётся зелёным кроме общего closure-теста, который видит уже существующие
  несогласованные hashes других файлов большого dirty package.
- Полный suite: `6088 passed`, `29 skipped`, `180 subtests`; один closure
  failure относится к отдельным ранее изменённым runtime-файлам, не к этому
  часовому ремонту.
- Trading mutations: `0`. Live/orders/risk/Telegram выключены.

## PARTIAL

- Clock persistence доказан одним полным post-boundary ladder capture.
- Полный reached → atomic → exact book → Transition V2 → size gate после этой
  boundary пока `0/2`: новых независимых reached-событий ещё не было.
- Предыдущие свежие переходы LLBG/UUWW доказали отдельную очередь 10–31 минут;
  это не исправлено данным ремонтом и требует другой boundary.

## NO_EVIDENCE

- Официального результата RKPK/Пусан за `2026-08-24` ещё нет.
- Поэтому переход 34→35 пока нельзя записывать как официальную отрицательную
  строку калибровки.

## CONTRADICTED

- Утверждение, что `CAUSAL_MARKET_CLOCK_INVALID` уже не повторялся после
  предыдущей boundary, опровергнуто свежими строками LLBG/ZGGG/ZHHH/ZUUU.
  Причина теперь локализована в потере точности времени.

## Rollback

Вернуть три файла из backup и дождаться следующего обычного timer-cycle.
Перезапуск торговых служб не требуется; данный сборщик paper/shadow-only.

