# Transition V2 Probability Calibration & Market Edge V1 — Stage 1

Дата проверки: 2026-08-22.

## Простой итог

Локальный аналитический слой построен, но калиброванные вероятности и рыночное
преимущество пока не доказаны. В доступной свежей выборке есть 93 размеченных
наблюдения из 23 независимых station-day. Все они относятся к слишком короткой
forward-волне: ни один walk-forward fold не имеет необходимых 20 полностью
предшествующих station-day. Поэтому результат честно остаётся
`RAW_AS_IDENTITY_FALLBACK`, без подгонки и без активации.

## Что реализовано

- Раздельные FULL и SIMPLIFIED вероятности сохранены без переобучения базовых
  моделей.
- Добавлен расширяющийся walk-forward по целым station-day, с запретом учиться
  на результате, который ещё не был известен к моменту проверки.
- Вес каждого station-day одинаков; несколько reached-переходов внутри дня не
  превращаются в несколько независимых дней.
- Добавлены Brier, accuracy, фиксированный ECE на 10 корзин и кластерный
  bootstrap по целым station-day.
- Калибровка разрешена только при наличии не менее 20 обучающих station-day и
  не менее 5 station-day с каждым классом результата. Иначе используется raw
  вероятность без изменения.
- Добавлен строгий causal market contract: первый доказанный post-decision
  стакан, exact identity, two-sided midpoint, ask-depth VWAP, полный объём,
  minimum order и явный статус неизвестной комиссии.
- Добавлен единый observation manifest: каждая карточка получает видимый
  ACCEPTED, REJECTED, WAITING или INVALID; молчаливых потерь быть не должно.

## Свежие факты Server68

- Probability receipts: 497.
- Размеченные причинные наблюдения: 93.
- Независимые station-day: 23.
- Пригодные walk-forward calibration folds: 0 из 23.
- Строки с доказанным post-decision MARKET midpoint: 0 из 93.
- Все 93 старые строки сохраняют `market_midpoint=null`; поздний стакан к ним
  не подставляется.

## Найденный технический дефект

Сборщик стакана уже измерял:

- время начала запроса;
- время получения ответа;
- длительность запроса;
- исходный timestamp стакана.

Но `atomic_probability_passport` отбрасывал первые три поля при построении
ролевой карточки. Поэтому позже было невозможно доказать, что стакан получен
после решения и что взят именно первый причинно допустимый результат.

## Repair

- Причинные часы теперь сохраняются в atomic passport без изменения данных.
- Для новых bundle сохраняется полная история внешних retry: номер, статус,
  причины и внутренние capture-attempts.
- Успешный retry считается первым валидным только когда вся предыдущая история
  присутствует и в ней нет более раннего `PROVEN`.
- Старые bundle без часов или полной lineage остаются rejected. История не
  переписывается и не достраивается догадками.
- Добавлен строгий adapter bundle → causal market evidence.

## Историческое ограничение

Ранее замороженный набор на 3591 строку упоминается registry и сохранёнными
моделями/хешами, но его канонические исходные строки не найдены ни в текущем
worktree, ни в проверенном read-only runtime Server68. Пересоздавать его из
поздних данных нельзя. Историческая калибровка остаётся `BLOCKED_SOURCE_MISSING`.

## Доказательство и безопасность

- Targeted: 74 passed; после обновления runtime identity отдельно 58 passed.
- Full suite after probability/market repair: 5973 passed; after adding frozen
  shadow economics, component latency and natural-canary lifecycle: 5985
  passed; final suite after the bounded-timeout runtime repair: 5986 passed,
  29 skipped, 180 subtests.
- Runtime не развёртывался и не перезапускался.
- Activation boundary не создавалась.
- Paper entries, bucket selection, sizing, owner, replacement, TP, cohort и
  PnL не менялись.
- Live, orders, risk и Telegram остаются выключенными.

## Verdict

`WAIT_FOR_EVIDENCE`.

## Runtime continuation

Read-only слой затем установлен на Server68 с отдельными market/edge
boundaries. Он уже доказал первый post-decision двусторонний book и выявил
последнюю потерю provenance: общий CLOB fetcher не сохранял возвращаемые
биржей `min_order_size` и `tick_size`. Потеря исправлена forward-only; старый
EHAM receipt не переписан. Две natural canary остаются `0/2`.

Финальный suite после deployment repairs: `5995 passed`, `29 skipped`,
`180 subtests`. Полный отчёт:
`docs/TRANSITION_CALIBRATION_EDGE_V1_READ_ONLY_DEPLOYMENT_2026-08-22.md`.

Следующий безопасный шаг — после зелёного полного suite подготовить отдельный
backup/deployment пакет только для сохранения будущих причинных часов. Два
естественных canary должны доказать, что новые bundle получают причинный
midpoint/VWAP и при этом не создают экономических действий. До этого никакой
активации калибровки или edge-фильтра нет.

## Подготовлено для следующей части V1

- `RAW_POSITIVE_EDGE` eligibility замораживается в момент получения causal
  стакана и не может измениться от будущего outcome.
- FULL и SIMPLIFIED получают отдельные hypothetical economics lines и никогда
  не суммируются как один портфель.
- При неизвестной комиссии доступен только gross hold result со статусом
  `NET_ECONOMICS_UNKNOWN`; net PnL не вычисляется как будто fee равна нулю.
- Добавлены строгие component latency records. Missing clocks остаются
  `WAITING`, невозможный порядок времени — `INVALID`.
- Canary lifecycle подготовлен со статусами `NOT_STARTED`,
  `WAITING_NATURAL_EVENT`, `VALIDATED`, `FAILED`. Synthetic/replay и второе
  событие того же station-day не считаются Canary 2.
- Server68 Edge Receipt больше не соревнуется с 45-секундным timeout при
  прежнем CPU quota 5%: effective timeout ограниченно увеличен до 90 секунд.
  Ручной и следующий естественный проход завершились успешно; модель и paper
  lifecycle не менялись.
