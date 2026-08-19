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

Две границы устанавливаются на Server68 отдельно и только вперёд:

1. `LOCAL_DAY_MAX_PROVENANCE_GUARD_V1` — collector backup, два WU/jump canary,
   проверка, что 24h max не участвует;
2. `SINGLE_OWNER_REPLACEMENT_V1` — отдельный backup, baseline всех прежних
   receipts без backfill, старые producers closeout-only, два owner canary.

До server canary runtime verdict остаётся `UNPROVEN`. Profitability остаётся
`NO_EVIDENCE`; для вывода нужны независимые post-boundary official closes и
положительный net результат без крупнейшего winner.

## Локальная проверка

- целевые контракты: `72 passed`;
- полный repository suite: `6111 passed, 29 skipped, 0 failed`;
- `180 subtests passed`;
- live, orders, risk и Telegram не включены.
