# Polymeteo — два фундаментальных ремонта 2026-08-19

## Простой итог

После PSF-разборов Сингапура, Шэньчжэня, Гуанчжоу и Уханя нельзя продолжать
добавлять отдельные правила под каждый график. Закрываются две общие причины:

1. локальный максимум станции обязан доказать станцию и локальный календарный
   день; максимум за скользящие 24 часа остаётся только справочным полем;
2. после новой границы только один causal-контур создаёт новые paper-входы, а
   один station-day владелец отвечает за капитал и replacement.

Это не новая формула прогноза и не обещание прибыли. Цель — перестать ставить
параллельные позиции и перестать принимать междневное поле за сегодняшний
достигнутый градус.

## LOCAL_DAY_MAX_PROVENANCE_GUARD_V1

- Identity: `settlement_station|local_date|native_unit`.
- Разрешены только монотонно накопленные текущие наблюдения той же станции и
  same-station/same-local-day WU history.
- `temp_max_24h_native` имеет роль
  `DIAGNOSTIC_ONLY_CROSS_DAY_WINDOW` и не может поднять максимум или выбрать
  корзину.
- Каждый новый station-max jump обязан нести `PROVEN` provenance receipt.
  Без него jump не создаётся.
- Старая когорта и существующие позиции не переписываются.

## SINGLE_OWNER_REPLACEMENT_V1

- Единственный forward-entry source:
  `causal_transaction_orchestrator_v1`.
- Он сохраняет порядок `weather selection → exact basket → adaptive minimum`.
  Цена и minimum order не выбирают корзину.
- Единственный экономический identity: `station|local_date`.
- Replacement разрешён только по более позднему причинному receipt, чистой
  settlement authority, точной достигнутой корзине, generation-aligned книге и
  полному bid-exit старой позиции до открытия новой.
- Все прежние активные paper-линии переводятся в closeout/observation-only.
  Их история, TP и official closeout сохраняются, но новых пересекающихся
  входов после boundary они не создают.
- Official settlement, realized paper TP и open mark остаются раздельными.

## Активация и доказательство

Две границы установлены на Server68 отдельно и только вперёд:

1. `LOCAL_DAY_MAX_PROVENANCE_GUARD_V1`: backup
   `/opt/weather-hunt/backups/foundational-provenance-20260819T1135Z/`,
   boundary `2026-08-19T11:34:10+00:00`. Два WU canary: `12/12` успешных
   rows, все provenance `PROVEN`, использование 24h max — 0.
2. `SINGLE_OWNER_REPLACEMENT_V1`: backup
   `/opt/weather-hunt/backups/single-owner-replacement-20260819T1138Z/`,
   boundary `2026-08-19T11:39:30.558158+00:00`. 61 прежний receipt заморожен
   как baseline, backfill отсутствует; два canary и финальный проход дали 0
   новых receipts/events/positions.

После активации закрыты три runtime-contract несовпадения, обнаруженные
fail-closed проверками: schema read model, legacy-safe отсутствие явного
`monetary_permission=false` и регистрация роли owner в topology. Causal
contract и его boundary не менялись. Точное `true` не нормализуется и остаётся
запрещённым. Пакетные backups:
`/opt/weather-hunt/backups/runtime-contract-44080fbe-20260819T1149Z/` и
`/opt/weather-hunt/backups/runtime-contract-d9bd1f73-20260819T1151Z/`.

Финальное серверное доказательство: runtime topology `PROVEN 102/102`, code
identity `PROVEN 354/354`, failed units 0, 12 прежних entry producers реально
имеют `--closeout-only`, а causal orchestrator — нет. Product read model
показывает canonical owner `SINGLE_OWNER_REPLACEMENT_V1`, все live/orders/
risk/Telegram разрешения выключены.

После tar deploy удалены ровно 20 AppleDouble `._*`, ошибочно попавших из
macOS как metadata. Синтаксическая проверка после очистки: 227 Python-файлов
без ошибок. Итоговый `blocked_integrity` общего preprint loop относится к
ожидаемому hardening block (`money_allowed=false`, 1 `WATCH_FAST` без денежного
разрешения), а не к runtime corruption; failed systemd units остаются 0.

Runtime repair теперь `PROVEN`. Profitability остаётся `NO_EVIDENCE`: новая
когорта имеет 0/20 независимых official closes. Для вывода нужны будущие
post-boundary official closes и положительный net результат без крупнейшего
winner.

## Локальная проверка

- целевые контракты после runtime closure: `78 passed`;
- полный repository suite: `6113 passed, 29 skipped, 0 failed`;
- `180 subtests passed`;
- live, orders, risk и Telegram не включены.
