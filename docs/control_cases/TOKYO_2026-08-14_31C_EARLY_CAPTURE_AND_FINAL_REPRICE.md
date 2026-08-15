# Токио / RJTT — 2026-08-14, 30→31°C и сохранённый runner

## Понятный итог

Polymeteo **заранее и исполнимо взял YES31 по 2¢**. Позже рынок сначала
поднял YES30 примерно до 82¢, а затем перевернулся в YES31 до 98–100%.
Обычные TP25/50/90 на YES31 закрыли всю альтернативную позицию слишком рано
по 4.31632¢; SPLIT сохранил 25% shares и поэтому удержал часть большого
движения. На ложном лидере YES30 те же ранние TP, наоборот, защитили прибыль
до его обнуления.

**Вердикт: PROVEN** для причинного paper-входа, исполнимых выходов и самого
рыночного переворота. **PARTIAL** для качества модели: одновременно были
открыты 29/30/31°C. **NO_EVIDENCE** для official settlement и для вклада
cycle4 — все три входа сделаны до его activation boundary.

## Что принесли новые скриншоты

| Capture | Что видно | Evidence |
|---|---|---|
| `2026-08-14T11:20:38Z` / 20:20:38 Tokyo | Full market: 31°C displayed `100.0%`; перед финальным скачком видны несколько поздних откатов | screenshot SHA256 `51af1ebe66e19e14c98cb44300278e31b3f8024cff122a2c2d34a73b448ac85b` |
| `2026-08-14T11:20:53Z` / 20:20:53 Tokyo | 30°C displayed `<1%`; перед обнулением линия поднималась примерно до 80–90% | screenshot SHA256 `23a8dc1e747fd87f3a9d9ab340accd135c4a938627b8be400a55f6359dfc4a8a` |

Скриншоты доказывают форму движения и финальное состояние интерфейса, но не
точное время каждой точки. Времена и исполнимость ниже восстановлены из
timestamped серверных книг, а не угаданы по оси графика.

## Причинная временная линия

| UTC / Tokyo | Погода, известная тогда | Рынок и действие | Оценка |
|---|---|---|---|
| Aug13 07:30 / 16:30 | Early P(31)=`7.383844%` | YES31 entry: bid/ask `1/2¢`, 50 shares, total cost `$1.049` | PROVEN |
| Aug13 16:45 / Aug14 01:45 | Authorized max25, GREEN | YES30 entry по4¢ и YES29 entry по17.142857¢ | PROVEN |
| Aug14 02:10 / 11:10 | Максимум ещё ниже30 | YES30 bid `7.2¢`; TP25/50 закрылись исполнимо | PROVEN |
| 02:20 / 11:20 | Рынок продолжал поднимать30 | YES30 executable avg bid `10.352¢`; TP90 закрылся | PROVEN |
| 03:35 / 12:35 | 30 ещё не подтверждён settlement | YES31 avg bid `4.31632¢`; все full-position TP-линии закрылись, каждая `+$1.00591` | PROVEN; линии альтернативны |
| 04:05 / 13:05 | Operational max29; settlement max28 | YES30 bid/ask `82/85.7¢`; это реальный глубокий рынок, не одиночная точка графика | PROVEN |
| 04:10 / 13:10 | Settlement observation 30°C в04:00, first seen04:10:09 | YES30 `80.3/83.8¢`; YES31 `9/11.8¢` | PROVEN |
| 04:20–04:30 / 13:20–13:30 | Operational max30; settlement receipt временами stale | YES30 держался bid `76.2–79.2¢`; YES31 `13.5–16.4¢` | PROVEN |
| 06:00 / 15:00 | Operational/observed max30 | YES30 `27.3/31.8¢`; YES31 `64.7/75.6¢`: переворот уже шёл до receipt 31 | PROVEN |
| 06:05 / 15:05 | Settlement ещё max30 | YES30 `0.3/0.5¢`; YES31 `95/96.3¢` | PROVEN |
| 06:15 / 15:15 | WU observation 31°C at06:00, first seen06:15:07 | YES31 `98/98.8¢`; YES30 без bid, ask0.1¢ | PROVEN |
| 09:56 / 18:56 | Operational max31; overall authority final pending | YES31 executable bid `99.9¢`; HOLD mark `+$48.8985` | PROVEN paper mark, not settlement |

Важная причинная деталь: рынок начал отдавать лидерство 31°C до того, как
наш WU collector получил 31°C receipt. Это не доказывает инсайд или ошибку
источника: быстрые участники могли видеть более ранние погодные данные. Для
нашей системы этот участок нельзя задним числом считать доступным
settlement-сигналом.

## Что именно сделала модель

Три уникальные entry-группы относятся к одному station-day и несут общий
вложенный paper-капитал `$3.13843`:

| Token / family | Entry | Что получилось |
|---|---|---|
| YES31 / `EARLY_RUN_MATCHED` | 50 shares по2¢; fee4.9¢; total `$1.049` | будущий displayed winner взят заранее; HOLD mark `+$48.8985`; SPLIT mark `+$13.0037` |
| YES30 / `PERSISTENT_VALUE_TOP2` | 25 shares по4¢; fee4.8¢; total `$1.048` | TP25/50 `+$0.66848`, TP90 `+$1.424`; max transient HOLD mark `+$20.57411`, затем свежий bid исчез |
| YES29 / `PERSISTENT_VALUE_TOP2` | 5.8333 shares по17.142857¢; fee4.143¢; total `$1.04143` | TP90 `+$1.32925667`; max transient HOLD mark `+$3.1594`, позднее fresh mark отсутствует |

TP25/TP50/TP90/SPLIT/HOLD — альтернативные выходы одной entry-группы. Их
нельзя складывать. YES29/30/31 — разные tokens, но один station-day; в
портфельном результате их нужно netting-овать как один погодный риск.

Official PnL пока не существует. Текущий portfolio mark также нельзя честно
назвать полным: YES29 и YES30 после collapse не имеют свежего bid, то есть
`2/3` позиций непереоцениваемы. Вся видимая положительная свежая mark-прибыль
сконцентрирована в крупнейшем winner YES31; результат «без крупнейшей сделки»
сейчас не доказан.

## Почему взяли, почему не добрали

- YES31 система увидела заранее через `EARLY_RUN_MATCHED`: model probability
  `7.38%` была выше ask2¢, min order и `$1`-исполнение проходили.
- YES29/30 система также взяла как `PERSISTENT_VALUE_TOP2` при GREEN authority.
  Поэтому это не чистое попадание в одну корзину, а ранняя трёхкорзинная
  экспозиция.
- Full-position TP25/50/90 на YES31 трактуют число как процент прибыли от
  дешёвой цены, а не как цену25/50/90¢. Поэтому даже TP90 сработал около4.3¢ и
  не сохранил основной скачок до99.9¢.
- SPLIT сохранил 12.5 shares после частичных выходов. Именно runner, а не
  полный TP, поймал крупное продолжение.
- На YES30 ранний выход оказался полезен: бумажная прибыль была реально
  исполнима, тогда как HOLD в итоге остался без свежего bid.
- Cycle4 не «пропустил» эти ранние сделки: все entry были до boundary
  `2026-08-13T22:01:58.339580Z`. После переворота покупка YES31 уже стоила
  75–99¢ и `$1` часто не выполнял minimum5 shares.

## Альтернативные объяснения переворота

1. Физический максимум сначала достиг 30°C, затем 31°C — подтверждено WU
   observations 04:00 и06:00Z и лучше всего объясняет финальную смену лидера.
2. Между ними рынок переоценивал шанс следующего градуса. Глубокие книги и
   несколько последовательных snapshots исключают объяснение одним случайным
   трейдом.
3. Часть отставания нашей authority — receipt latency/freshness, а не слабость
   probability surface. Поэтому settlement safeguard ослаблять нельзя.

## Повторяется ли паттерн

Fingerprint: `early exact bucket captured / adjacent exposures / reached degree
temporarily leads / next degree later wins / full TP under-retains winner /
split runner preserves upside`.

Ближайший Tokyo-контроль —
`TOKYO_2026-08-12_RUN_CONSENSUS_29C_HOTTER_REENTRY.md`: точная ранняя корзина
тоже была взята, но появилась соседняя проигрышная экспозиция. На двух последних
reviewed Tokyo days ранняя exact корзина присутствует `2/2`, и соседняя
экспозиция тоже `2/2`. Это повторяемый сигнал для исследования, но выборка
слишком мала для изменения формулы.

## Проверка прежнего ремонта

- Early exact-bucket capture: **supported**, но только legacy/pre-boundary.
- Split runner как защита крупного продолжения: **supported in this case**.
- Универсальная доля runner или новая TP-формула: **NO_EVIDENCE**.
- Settlement authority safeguard: **не менять**.
- Независимая прибыль cycle4: **NO_EVIDENCE**, forward cohort ждём.

## Что фиксируем в обучении

Без ретроактивного изменения текущей когорты заводим frozen comparison:

1. full TP25/50/90 против SPLIT+runner на новых post-boundary entries;
2. отдельно exact winner и netted station-day PnL со всеми adjacent tokens;
3. market и limit paper execution, `$1` VWAP, min order, fee, spread и depth;
4. official settlement, realized paper TP и open mark — тремя разными полями;
5. отчёт с капиталом, unmarkable positions, крупнейшим winner и результатом
   без него.

Модельное решение можно принимать только после независимых official closeouts,
где SPLIT+runner улучшает after-cost station-day PnL не за счёт одного winner.
До этого кейс учит нас сохранять runner, но не разрешает подгонять его размер.
