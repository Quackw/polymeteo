# Polymeteo: доказательство готовности runtime к 21 августа

## Простой итог

Канонический paper-контур готов продолжать естественное наблюдение 21 августа.
Оперативный источник сохранён, но не получил права выбирать корзину или
открывать позицию. Ремонт улучшает доставку, повтор замены, причинную запись и
устойчивость аналитики; он не добавляет причин отказа и не меняет торговую
гипотезу.

## Что имели до ремонта

- Старая корзина могла остаться у единственного owner, если при первой попытке
  replacement не было свежего исполнимого exit bid/depth.
- Hot ladder journal записывал часть служебных refresh-полей как новые события.
- Opportunity lifecycle загружал 38 MB causal state с 15 005 ненужными
  heating epochs и падал по памяти.
- Canonical Event Ledger сравнивал живые входные файлы до и после сборки и мог
  ошибочно объявить изменение source state, хотя systemd не давал ему права
  записи.
- Отдельная legacy station-max forward cohort читала 335 MB state, уходила в
  timeout и занимала сотни MB swap.

## Что изменено

1. Replacement теперь имеет видимое промежуточное состояние
   `WAITING_OWNER_REPLACEMENT`, повторяется при следующем свежем поколении
   стакана и создаёт не более одной замены.
2. Ladder journal различает реальное изменение operational weather/book от
   служебного обновления возраста receipt. Добавлен редкий heartbeat.
3. Opportunity lifecycle получает компактную top-level проекцию только нужных
   полей.
4. Canonical ledger сначала атомарно фиксирует стабильные snapshots proposal,
   owner и Edge Receipt, затем строит append-only события из одного поколения.
5. Legacy station-max cohort временно остановлена без удаления state или
   evidence. Её источники продолжают сбор, поэтому после отдельного компактного
   ремонта возможен catch-up.
6. Runtime health больше не требует выдуманных `+1/+2` books, когда текущая
   рыночная корзина уже является терминальной `≥N`. Отсутствие обычной
   нетерминальной книги по-прежнему остаётся ошибкой.

## Что намеренно не менялось

- heating/remaining-heat formula;
- exact-next selector и bucket rules;
- settlement authority;
- цены или вероятности как причина выбора;
- owner semantics и текущая cohort;
- $1 / minimum 5 shares sizing contract;
- TP25/50/90;
- live trading, orders, risk и Telegram.

Все добавленные измерительные пути сохраняют `decision_influence=false` и
`fail_open_for_paper_entry=true` там, где применяется Edge Receipt.

## Проверки и canary

- Owner replacement: 4 targeted tests; isolated и production canary прошли.
- Ladder/owner/operator/atomic/registry scope: 145 passed.
- Projection/snapshot/owner/ladder/atomic scope: 109 passed.
- Opportunity lifecycle: два естественных canary, 615 cards, 582 unique risks,
  peak около 88.9 MB, swap 0.
- Canonical Event Ledger: два canary `PROVEN`; 169 evidence, 42 owner decisions,
  18 positions, 33 proposals, appended 0 на повторном idempotent запуске.
- Runtime code identity server68: `PROVEN`.
- Server68 healthcheck: success.
- Terminal-tail health tests: 192 passed; два server canary сохранили
  `intraday_settlement_station_positive_yes_chain=PROVEN`, topology hash
  mismatch 0 и paper evidence `NEEDS_EVIDENCE`, а не `BROKEN`.
- Server174 executor: active/running; `POLYMETEO_LIVE_TRADING_ENABLED=false`,
  auto bot и все Telegram-направления false, safe mode `collector`.

## Dale Proof

### PROVEN

- Отсутствующий receipt и аналитическая ошибка не блокируют paper-entry.
- Временное отсутствие exit book больше не уничтожает replacement-намерение.
- Canonical ledger читает согласованное поколение входов и не создаёт дубль на
  повторном запуске.
- Оперативный WU/atomic source свежий и продолжает сохранять temperature,
  maximum, station/source identity и causal books.
- Live, orders, risk и Telegram не включались.

### PARTIAL

- Давление ladder journal снижено, но дневной causal journal всё ещё растёт
  примерно на сотни MB/час. До полуночи прогноз диска около 90%, ниже
  критического порога 92%; автоматическое сжатие закрытого дня назначено на
  00:10 UTC. Фактическое освобождение места надо подтвердить после timer run.
- Legacy station-max cohort безопасно снята с расписания, но её компактный
  reader и catch-up ещё не реализованы.

### NO_EVIDENCE / UNPROVEN

- Этот технический ремонт сам по себе не доказывает прибыль и не доказывает,
  что operational source должен получить право входа.
- Нет основания менять формулу по результатам скриншотов 20 августа.
- Полный repository suite не имеет чистого исходного baseline в текущем dirty
  worktree; поэтому заявляется только проверенный scoped suite.

### CONTRADICTED

- Утверждение «вся архитектура полностью приведена в порядок» противоречит
  оставшимся legacy journal/state хвостам. Канонический путь готов, но cleanup
  продолжается отдельными безопасными этапами.

## Server/runtime health

- Server68: disk 87.7%, около 9.4 GB free; RAM available около 2.4 GB; swap
  used около 288 MB после снятия тяжёлой cohort.
- Deadman failure означает предупреждение прогноза диска, а не отказ weather,
  owner или canonical ledger.
- Server174: disk 65%, около 28 GB free; RAM available около 2.6 GB; executor
  active.

## Activation boundaries и backups

- Owner replacement backup:
  `/opt/weather-hunt/backups/owner-replacement-retry-v1-20260820T200416Z`.
- Ladder pressure backup:
  `/opt/weather-hunt/backups/ladder-hot-journal-pressure-v1-20260820T2010Z`.
- Ladder causal signature backup:
  `/opt/weather-hunt/backups/ladder-causal-signature-v1-20260820T2022Z`.
- Opportunity compact input backup:
  `/opt/weather-hunt/backups/opportunity-lifecycle-compact-input-v1-20260820T2028Z`.
- Canonical ledger stable ingress backups:
  `/opt/weather-hunt/backups/canonical-event-ledger-headroom-v1-20260820T2034Z`
  и
  `/opt/weather-hunt/backups/canonical-event-ledger-stable-input-v1-20260820T2040Z`.
- Legacy cohort pause record:
  `/opt/weather-hunt/backups/station-max-forward-cohort-runtime-pause-20260820T2038Z`.
- Terminal-tail health contract backup:
  `/opt/weather-hunt/backups/terminal-tail-health-contract-v1-20260820T2048Z`.

## Rollback

Каждый изменённый script/drop-in восстанавливается из соответствующего backup,
после чего выполняются `systemctl daemon-reload` и два canary. Legacy cohort
можно вернуть без потери данных:

```text
systemctl start weather-station-max-jump-forward-cohort-v1.path
systemctl start weather-station-max-jump-forward-cohort-v1.timer
```

Возвращать её до компактного reader не рекомендуется: прежний путь уже
воспроизвёл timeout и высокий swap.

## Значение для сделок и прибыли

- Количество paper-входов не ограничено новым фильтром.
- Выбор корзины не изменён.
- Replacement перестал молча теряться при временно неполном exit book.
- TP не изменён и по-прежнему требует исполнимый bid/depth.
- Прибыль не пересчитана и не заявлена. Ремонт делает будущее доказательство
  честнее: operational observation, решение owner, execution и ledger теперь
  лучше связаны одним причинным поколением.

## Следующий безопасный этап

1. После 00:10 UTC подтвердить успешный archive run, объём gzip и свободное
   место; deadman должен дать два чистых цикла восстановления.
2. Утром проверить первую естественную цепочку 21 августа: operational source
   → authority → exact-next → owner → paper execution → Edge Receipt.
3. Отдельно спроектировать компактный reader для legacy station-max cohort,
   выполнить replay/catch-up и только затем вернуть её timer/path.
4. Не менять формулу до накопления независимых forward closes.
