# Wuhan operational-high Edge Receipt v1 — Dale Proof

## Простой итог

Новый оперативный максимум ZHHH теперь подключён к существующему Edge Receipt
как read-only измерение. Для каждого нового post-boundary максимума карточка
сохраняет из одной атомарной генерации три независимые стороны: YES уже
достигнутого градуса, NO предыдущего точного градуса и YES следующего точного
градуса. Карточка не выбирает сделку, не создаёт owner/position, не меняет
размер и не складывает свой результат с другими стратегиями.

## Граница и идентичность

- Git commit: `52eba96b`.
- Server68 operational-high activation boundary:
  `2026-08-20T10:10:38.075216+00:00`.
- Старый журнал принят ровно до byte offset `11268057`; backfill не создавался.
- Backup: `/opt/weather-hunt/backups/wuhan-operational-edge-20260820T1030Z`.

## Что изменено

- Edge Receipt читает append-only результаты уже существующего
  `station_max_jump_atomic_v1` с сохранённого byte offset.
- Scope v1 ограничен ZHHH. Из доказанного gzip evidence bundle сохраняются
  source time/provenance, previous/reached max, generation identity, три книги,
  bid/ask ladders, depth, spread, $1 fill, minimum-five diagnostic, book hash.
- Достигнутый максимум помечается `PROVISIONAL_REACHED_OBSERVED`, а не
  финальным максимумом. Terminal truth остаётся `UNPROVEN`.
- Статус всегда `OBSERVATION_ONLY`; `eligible_for_profit_proof=false`.
- Повторный результат подавляется по immutable request/generation identity.
- Ошибка чтения evidence bundle создаёт `RECEIPT_ERROR`, но
  `paper_entry_blocked=false`.

## Что намеренно не менялось

Heating, remaining heat, exact-next selector, authority, bucket rules,
price/probability gates, owner, execution, $1/minimum5/adaptive cap, replacement,
TP25/50/90, cohort и PnL не менялись. YES и NO разрешены как наблюдаемые роли;
никакая из сторон не получает приоритет или право входа.

## Проверки

- Targeted Edge Receipt: `14 passed`.
- Связанный scope atomic/owner/systemd: `68 passed`.
- Полный suite: `6191 passed, 29 skipped, 180 subtests passed`, 0 failures.
- Canary 1: реальный ZHHH20 35→36 bundle одной generation сохранил
  YES36 ask19¢, NO35 ask24¢, YES37 ask4¢; position_created=false.
- Canary 2: отсутствующий bundle дал RECEIPT_ERROR; paper-entry не блокирован,
  SHA owner до/после одинаков.
- Runtime Edge service: success/exit0/restarts0; path и timer active.
- Перед и после первой runtime-активации SHA owner, proposal board и старого
  station-max state совпали.

## Dale Proof

### PROVEN

- Реальный архив ZHHH 35→36 корректно превращается в одну read-only карточку
  с тремя сторонами одной book generation.
- Ошибка карточки fail-open и не меняет owner.
- Runtime установлен, sandbox разрешает запись только в Edge output.
- Формула, выбор корзины, sizing, paper-entry и PnL этим ремонтом не изменены.

### PARTIAL

- Универсальное «каждый будущий максимум появится без задержки» пока не
  доказано естественным post-boundary событием. Upstream atomic collector
  периодически достигает своего старого `TimeoutStartSec=120`; pending requests
  сохраняются и некоторые последующие проходы завершаются, но задержка возможна.

### NO_EVIDENCE / UNPROVEN

- Нет нового естественного ZHHH maximum после boundary.
- Нет official close post-boundary, поэтому прибыль или улучшение входов этим
  ремонтом не доказаны и не заявляются.

### CONTRADICTED

- Нет противоречия заявлению о read-only/non-influence.
- Противоречит доказательствам только более сильное утверждение о гарантированной
  мгновенной доставке каждого maximum: текущие upstream timeouts его не позволяют.

## Здоровье и rollback

Disk 76% (20GiB free), RAM available 2.7GiB, swap used около61MiB. Edge service
использовал около26MiB, ограничен CPU5%/Memory96M и имеет PrivateNetwork=true.

Rollback: вернуть script и два systemd manifest из backup, выполнить
`systemctl daemon-reload`, перезапустить только Edge path/timer/service. Edge
state можно оставить для аудита; если требуется точное восстановление projection,
вернуть только сохранённый `state.json`. Owner/source/paper states не заменять.

