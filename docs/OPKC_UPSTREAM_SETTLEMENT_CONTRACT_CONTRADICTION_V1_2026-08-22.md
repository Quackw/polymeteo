# OPKC / Karachi upstream settlement contract contradiction v1

## Простой итог

В рынке Карачи правила и ссылка источника указывают на две разные физические
станции:

- правила: `OPMR / Masroor Airbase`;
- ссылка Weather Underground: `OPKC / Jinnah International Airport`.

Это противоречие находится в опубликованном контракте рынка. Его нельзя
исправить выбором «удобной» стороны внутри Polymeteo. Исправлена наша
обработка: обе стороны сохраняются раздельно, автоматическая подмена запрещена,
а такой station-day не допускается к причинному обучению и автоматической
атрибуции результата до внешнего разъяснения.

## Первопричина

Предыдущий парсер мог сохранить название из правил `Masroor Airbase`, но код
`OPKC` вывести из URL. В одной declared identity оказывались имя одной станции
и код другой. Отдельный конфликт уже был видим, однако смешанная пара оставляла
риск для downstream-потребителей.

Официальные первичные доказательства:

- Polymarket 21, 22 и 23 августа публикует Masroor в правилах и URL с окончанием
  `/OPKC`;
- Pakistan Airports Authority и ICAO называют `OPKC` Jinnah International;
- ICAO OPMET и официальный отчёт Pakistan Bureau of Aircraft Safety
  Investigation называют `OPMR` Masroor и отдельно `OPKC` Jinnah.

## Ремонт

- Добавлен узкий доказанный registry только для конфликтующей пары:
  `OPMR / Masroor Airbase`, `OPKC / Jinnah International Airport`.
- Rule-side identity больше не наследует код из URL при известном конфликте.
- Сохраняются отдельные поля:
  `declared_station_code=OPMR`, `resolution_url_station_code=OPKC`.
- Контракт получает структурированный конфликт
  `RULES_STATION_VS_RESOLUTION_URL_STATION`.
- Явно фиксируются:
  `upstream_contract_clarification_required=true`,
  `automatic_outcome_attribution_allowed=false`,
  `causal_training_eligible=false`,
  `nearest_station_fallback_forbidden=true`.
- Оперативная погода OPKC остаётся доступной только как наблюдение и не может
  скрыть конфликт settlement identity.

## До / после

- До: OPKC был `MISMATCH`, но declared pair могла выглядеть как
  `OPKC + Masroor Airbase`.
- После: конфликт представлен честно как `OPMR / Masroor` против
  `OPKC / Jinnah`; статус остаётся `MISMATCH` намеренно.
- Frozen-47 не раздут: `46 MATCH / 1 MISMATCH`; восстановленных причинных строк
  за счёт ослабления проверки — `0`.

## Проверки

- OPKC без явного station code не может быть переименован URL-ом.
- Даже ошибочно сохранённый upstream code `OPKC` исправляется на rule-side
  `OPMR`, если имя правил доказанно Masroor.
- Оперативная доступность OPKC не делает decision readiness истинной.
- Одинаковый противоречивый шаблон 21/22/23 августа fail-closed.
- Другие 46 frozen markets сохраняют прежний итог.
- Targeted settlement identity/parity: `31 passed`.
- Full project suite: `6046 passed, 29 skipped, 180 subtests`.

## Безопасность

- Deployment, restart и activation boundary: `0`.
- Формула, корзина, FULL/SIMPLIFIED, sizing, TP, owner, позиции, cohort и PnL
  не менялись.
- Новых paper/live сделок нет; live/orders/risk/Telegram выключены.
- Прошлые результаты Карачи не переписаны.

## Вердикт

`UPSTREAM_CONTRACT_CONTRADICTION_CONTAINED`

Наша техническая утечка identity закрыта. Сам опубликованный контракт остаётся
противоречивым и может стать однозначным только после официального разъяснения
или исправления источника со стороны Polymarket.
