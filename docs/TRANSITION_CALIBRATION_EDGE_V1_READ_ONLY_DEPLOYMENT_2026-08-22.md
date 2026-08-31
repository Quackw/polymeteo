# Transition Calibration & Market Edge V1 — read-only deployment

Дата: 2026-08-22.

## Простой итог

На Server68 установлен только наблюдательный слой. Он получает парные оценки
FULL/SIMPLIFIED, после решения отдельно запрашивает первый причинно допустимый
стакан и строит карточку edge/latency/economics. Он не может открыть paper- или
live-позицию, выбрать корзину, изменить owner, risk, sizing или TP.

Прибыль пока не доказана. Две независимые естественные canary ещё не получены.

## Что изменено

- Добавлен GET-only post-decision market capture с окном не более 300 секунд,
  максимум тремя попытками и полной временной lineage.
- Для захвата рынка и аналитической проекции созданы разные forward-only
  activation boundaries:
  - market: `2026-08-22T07:43:30Z`;
  - edge: `2026-08-22T07:43:31Z`.
- Аналитический worker ограничен `CPUQuota=15%`, `MemoryMax=192M`,
  `TimeoutStartSec=180`; увеличение времени устраняет гонку с нормальным
  проходом примерно на 17.6 CPU-seconds и не повышает торговые полномочия.
- Запись worker физически ограничена собственной папкой через
  `ProtectSystem=strict`, `ReadOnlyPaths` и единственный `ReadWritePaths`.
- Параллельное обновление старого owner теперь показывается отдельно как
  external concurrent change, а не ошибочно приписывается новому слою.
- Неполный естественный случай получает `WAITING_EVIDENCE`, а не ложный
  `FAILED`.
- Официальный CLOB book endpoint уже возвращал `min_order_size` и `tick_size`,
  но общий fetcher отбрасывал их. Поля теперь сохраняются с исходным ответом.
  Старые стаканы не переписываются.

## Dale Proof

### PROVEN

- Runtime code identity: `203/203 PROVEN`.
- Runtime topology: `109/109 PROVEN`, missing registrations `0`, hash mismatch
  `0`, failed last-run units `0`.
- Первый post-decision двусторонний стакан получен для EHAM: bid `4c`, ask
  `6c`, решение было раньше запроса. Он не засчитан как полный edge, потому что
  старый fetch ещё не сохранял minimum-order provenance.
- Свежий прямой CLOB ответ для того же token содержит
  `min_order_size=5`, `tick_size=0.01`; repair сохраняет именно эти поля.
- Последний законченный projection: `524` receipts, `300 REJECTED`,
  `2 INVALID`, `222 WAITING`; молчаливых экономических действий нет.
- Три post-boundary естественных события видимы как `WAITING_EVIDENCE`,
  failed natural events `0`.
- Полный suite: `5995 passed, 29 skipped, 180 subtests`.

### PARTIAL

- Первый причинный post-decision market book доказан, но полный edge receipt с
  новым minimum-order provenance ещё должен появиться на следующем естественном
  событии.
- Canary 1 и Canary 2 остаются `WAITING_NATURAL_EVENT` (`0/2 validated`).

### NO_EVIDENCE

- Нет доказанной калиброванной прибыли, net edge и двух независимых official
  closes для этого слоя.
- Не доказана готовность к paper activation.

### CONTRADICTED

- Предположение, что atomic book можно считать post-decision, опровергнуто:
  в LTAC book request был раньше финального probability decision.
- Предположение, что отсутствие minimum-order связано с биржей, опровергнуто:
  поле присутствует в официальном CLOB ответе и терялось локальным fetcher.

## Backup и rollback

- `/opt/weather-hunt/backups/transition-calibration-edge-v1-20260822T074000Z`
- `/opt/weather-hunt/backups/transition-calibration-boundaries-v1-20260822T074400Z`
- `/opt/weather-hunt/backups/transition-calibration-canary-confinement-v1-20260822T075100Z`
- `/opt/weather-hunt/backups/transition-calibration-min-order-provenance-v1-20260822T075500Z`

Rollback: отключить только новые market path/timer и edge timer, восстановить
перечисленные файлы из соответствующего backup и выполнить daemon-reload.
Накопленные журналы не удалять.

## Safety

- `economic_authority=false`, `decision_influence=false`, `orders_sent=false`.
- Formula, exact-next, bucket, sizing, owner, replacement, TP, cohort и PnL
  accounting не менялись.
- Live, real orders, risk и Telegram выключены.
- Server68: disk `76%`, RAM available около `3.0 GiB`, swap used около `67 MiB`.
- Paper evidence health: `NEEDS_EVIDENCE`, не авария; code/topology зелёные.

## Verdict

`WAIT_FOR_TWO_NATURAL_CANARIES`.

Останавливаться перед paper/live/owner activation. Следующий допустимый шаг —
только дождаться естественной карточки, в которой post-decision book содержит
min-order/tick provenance, затем второй независимой station-day canary.
