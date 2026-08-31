# Polymeteo Stabilization Repair V2 — ТЗ 2026-08-28

## Цель

Вернуть исследовательский runtime Polymeteo в доказуемо устойчивое состояние,
не меняя торговую модель и не ослабляя evidence-гейты:

`безопасный диск -> единый release runtime -> причинная доставка <= 5 минут ->
health GREEN -> продолжение forward-сбора`.

Ремонт считается инфраструктурным. Он не должен увеличивать число входов за
счёт изменения вероятностей, фильтров или торговых правил.

## Исходное доказанное состояние

- Server68 — единственный владелец paper state, daily PnL и settlement
  accounting; Server174 — executor/forecast compute без PnL-authority.
- Source identity для двух ближайших market-day доказана `102/102`.
- После boundary `TRANSITION_MULTISTEP_DELIVERY_V1_20260828T042000Z`:
  `11 atomic -> 11 requests -> 11 cards`, delivery gaps `0`.
- Три post-boundary случая нарушили причинную цель 300 секунд:
  `ZUCK 35->36`, `UUWW 13->14`, `ZHHH 36->37`.
- Три активных журнала Server68 занимают более 4 ГБ и дают прогноз диска около
  90% к UTC-полуночи.
- Runtime identity доказана, но topology видит дочерний процесс из предыдущего
  immutable release.
- Полного свежего Synoptic fleet shadow report нет.

## Scope 1 — безопасное журналирование

Целевые журналы:

- `temperature_ladder_books/books_{date}.jsonl`;
- `us_temperature_ladder_books/books_{date}.jsonl`;
- `airport_degree_transition_shadow_v1/journal/airport_degree_transition_{date}.jsonl`.

Перед изменением необходимо построить рекурсивную карту всех writers/readers,
systemd units, supervisor children, cron jobs, health checks и архиваторов.

Допустимый ремонт обязан:

1. Сохранять полный неизменяемый evidence и SHA-256.
2. Не обрезать активный файл, пока хотя бы один reader не умеет читать
   segmented representation.
3. Не создавать shared writers.
4. Не терять ни одной строки между snapshot, seal и продолжением записи.
5. Иметь узкий backup и rollback.
6. После canary снизить прогноз использования `/` к следующей UTC-полуночи
   ниже warning boundary 88% либо честно оставить статус `PARTIAL`.

Запрещено вручную удалять активные журналы, state, positions, owners или
неизменяемые evidence bundles.

## Scope 2 — причинная задержка

Для `ZUCK 35->36`, `UUWW 13->14`, `ZHHH 36->37` восстановить:

`source observed -> source first seen -> bridge intake -> atomic book ->
transition request -> model decision -> canary card`.

Для каждого ребра посчитать задержку и определить первый медленный этап.
Исправлять только доказанную причину. Нельзя:

- ослаблять 300-секундный SLA;
- подменять first-seen более поздним timestamp;
- использовать поздний стакан;
- переигрывать исторический PnL;
- считать старый случай новым forward proof.

После ремонта нужны минимум два новых естественных случая с полной трассой,
`delivery_gaps=0` и `source_first_seen_to_decision_seconds <= 300`.

## Scope 3 — единый runtime release

Устранить ситуацию, когда дочерний процесс `weather-hunt.service` продолжает
исполнять project entrypoint из предыдущего release.

Нужно доказать:

- каждый новый child разрешается через активный `/opt/weather-hunt/new-chat`;
- старый child либо естественно завершён, либо безопасно перезапущен только
  после доказательства его роли и writable targets;
- recursive supervisor closure `PROVEN`;
- canonical hash mismatches `0`;
- shared writable targets `0`.

## Scope 4 — Synoptic fleet shadow

Восстановить свежий read-only fleet collector на существующем secret/env.
Токен не выводить и не записывать в Git/отчёты.

Collector должен публиковать безопасный status по каноническому списку станций
и отдельно сравнивать доступные Synoptic series с публичным NOAA/WRH и
AviationWeather. Synoptic остаётся `shadow_only` и не меняет authoritative
reached, Transition V2, paper entry или PnL.

## Обязательная безопасность

Не менять:

- FULL/SIMPLIFIED, веса, калибровку и P(next);
- exact-next и Fahrenheit semantics;
- value policy и пороги;
- minimum `$1`, order minimum, fees и VWAP;
- owner, sizing, TP и lifecycle policy;
- существующие positions и исторический PnL;
- live trading, orders, risk и Telegram.

Перед runtime-изменениями: orientation proof, pre-state hashes, узкий backup.
После изменений: профильные тесты, полный suite, immutable release, один canary,
runtime identity, topology, failed units, disk/RAM/swap и paper-state audit.

## Критерий готовности

`GREEN` разрешён только если одновременно доказано:

- активные журналы сохраняют полную доказательность и диск безопасен;
- `atomic = requests = cards`, delivery gaps `0`;
- минимум два новых естественных решения укладываются в 300 секунд;
- runtime identity и recursive topology `PROVEN`;
- `systemctl --failed = 0` на Server68 и Server174;
- Synoptic collector свежий либо честно `PARTIAL` с независимым NOAA path;
- positions/owners и исторический PnL не переписаны;
- live/order/risk/Telegram mutations `0`.

Если любой пункт не доказан, итог — `PARTIAL`, а не декларация полного ремонта.
