# Polymeteo — единый пакет ремонта после PSF 17 августа 2026

## Итог

Сегодняшние контрольные случаи не требуют множества независимых стратегий.
Большинство наблюдений сводится к одному архитектурному разрыву:

`causal candidate → execution receipt → одна economic position → upgrade → TP/HOLD → official closeout`

Сейчас каждый участок этой цепочки частично существует, но accepted receipts
разбросаны по broad observers, ранний station-day slot блокирует более сильную
корзину, а TP и settlement не всегда получают одну и ту же позицию. Поэтому
основной ремонт оформляется как **Unified Opportunity Lifecycle v2**, а не как
новая погодная формула или седьмой торговый цикл.

Live trading, orders, risk и Telegram остаются выключены. Существующие чистые
когорты не переписываются; новый код получает новую activation boundary.

## Что уже сделано и не переделываем

1. **Paper Execution Engine v1** — единая механика bid/ask, VWAP, minimum order,
   fees и depth.
2. **Adaptive Minimum Receiver v1** — умеет увеличить paper cash только до
   exchange minimum после независимо валидного selector signal.
3. **Opportunity Lifecycle v1** — базовое состояние opportunity/position и
   экономическая дедупликация.
4. **Pre-rotation Market Lag Receiver v1** — отдельная frozen paper-линия
   задержки station signal → market rotation.
5. **Cycle 6 rotation/transition observers** — продолжают собирать свою
   forward-когорту без изменения формулы.
6. **Source authority и official closeout** — settlement history остаётся
   авторитетом; fast/aviation источники не заменяют official result.

Эти компоненты используются как строительные блоки. Параллельные execution,
TP или PnL реализации не создаются.

## Пакет A — Unified Opportunity Lifecycle v2

Это главный ремонт. Он объединяет Лондон, Милан, Хельсинки, Джидду,
Сан-Франциско, Мехико и Тель-Авив.

### A1. Immutable accepted receipt

- Любой доказанный `PAPER_ENTRY` сохраняется неизменно.
- Поздний rejection или более свежая observation не может стереть ранее
  исполнимый вход.
- Источник, generation, token, book hash, VWAP, shares и fee остаются частью
  receipt.

Закрывает: Jeddah superseded receipt, broad captures without durable ownership.

### A2. Один economic opportunity и один capital ledger

- Ключ риска: `station + local_date + mutually-exclusive market event`.
- Повторные receipts одного token и альтернативные market/limit policies не
  складываются как прибыль.
- Broad observer, Cycle6, lag receiver и adaptive receiver могут предлагать
  кандидатов, но position owner один.

Закрывает: overlapping paper baskets и завышенный PnL.

### A3. Causal slot upgrade

Ранний slot можно заменить поздней корзиной только если одновременно:

- кандидат является settlement-authorized reached bucket;
- evidence существовал до market repricing;
- atomic identity и generation доказаны;
- новый after-cost edge/position state сильнее текущего по frozen policy;
- старый риск закрыт или перенесён без двойной экспозиции.

Operational-only maximum не имеет права инициировать upgrade.

Закрывает: London27 vs24, Milan31 vs28, Tel Aviv31 vs30, SF68 vs66,
Mexico27 vs23.

### A4. Единый exit owner

- Position получает causal TP25/TP50/TP90/HOLD lanes сразу после entry/upgrade.
- На каждом exit сохраняется full-position или tranche bid VWAP, depth, fee и
  remaining shares.
- TP receipt действительно уменьшает shares/capital; график или ask не
  считается продажей.
- Official settlement закрывает только оставшийся HOLD, не пересчитывает
  realized TP.

Закрывает: Helsinki, Milan31, Jeddah, Istanbul tranche accounting, Amsterdam20.

## Пакет B — Source-role и arrival-lag integrity

Это часть того же lifecycle, а не новая стратегия.

### B1. Strict source-role barrier

- WU exact settlement station/history определяет reached bucket и official
  closeout.
- Fast current/aviation допускаются для скорости нагрева и jump detection.
- Operational-only max не создаёт settlement candidate и не повышает slot.
- При конфликте quarantined только затронутая корзина; валидные нижние
  кандидаты продолжают наблюдаться.

Закрывает: London operational28 vs settlement27, Tel Aviv32 vs31.

### B2. Reached-bottom arrival-lag guard

Перед покупкой обвалившейся уже достигнутой корзины:

- проверить freshness последнего settlement observation;
- проверить ожидается ли следующий station report или есть необработанный
  exact observation;
- учитывать market rotation против старой корзины как warning, а не считать
  цену0.1–1¢ автоматически value;
- не разрешать bottom entry без положительного fresh edge на текущую корзину.

Закрывает: Amsterdam20, купленную за минуты до arrival нового21 print.

Этот guard проходит отдельную frozen forward validation. Исторический
Амстердам не используется для подгонки численного threshold.

## Пакет C — Execution sizing, уже частично реализован

Adaptive minimum сохраняем, но отделяем от selector:

- он не превращает любую видимую корзину в хороший сигнал;
- cash увеличивается только до exact minimum shares и в пределах cap;
- market и limit paper policies остаются альтернативами одного риска;
- все fees, spread, slippage и depth обязательны.

Закрывает/проверяет: Guangzhou34, Karachi31, Chongqing36, Tel Aviv31.

Статус: **execution mechanism implemented; profitability forward pending**.
Амстердам20 доказывает, почему adaptive sizing нельзя использовать без
freshness/value gate.

## Пакет D — отдельные модельные shadow-гипотезы

Эти пункты нельзя смешивать с архитектурным ремонтом и нельзя включать в
текущую когорту задним числом.

1. **Terminal Step-Skip Bridge** — Munich27: правильная корзина долго была +3,
   затем стала +1 только после repricing.
2. **Reheat Terminal Value Bridge** — Beijing33/Wuhan34: повторный нагрев после
   локального охлаждения; вход только при fresh positive edge.
3. **Reached Current-NO Invalidation** — current-NO должен терять eligibility
   после exact reached print.
4. **HKO same-generation evidence adapter** — Hong Kong-specific мост exact
   high-water → frozen transition contract.

Каждая линия получает собственный contract, activation boundary и минимум
20 независимых station-days либо заранее заданный меньший stop condition.
Ни одна не меняет Cycle6 до forward evidence.

## Что не ремонтируем по одному красивому скрину

- **Busan26:** broad capture существовал; это распределение/дедупликация, не
  доказанный новый model defect.
- **Wuhan34:** ранний выигрышный вход виден только hindsight; защитный фильтр
  нельзя снимать без fresh edge.
- **20°C Amsterdam transient:** без timestamped bid/depth и exit receipt это не
  realized TP.
- Любую корзину, которая позже стала 99–100%, нельзя автоматически объявлять
  доступной сделкой.

## Очередность реализации

### P0 — доказательность и отсутствие ложного PnL

1. Immutable receipts + один economic ledger.
2. Один exit owner с настоящим уменьшением shares.
3. Strict source-role barrier и local quarantine.

### P1 — вернуть пропущенную прибыль

4. Settlement-authorized causal slot upgrade.
5. Подключить broad/Cycle6/lag/adaptive receipts к одному lifecycle.
6. Arrival-lag guard для reached-bottom entry.

### P2 — отдельные forward model shadows

7. Step-skip.
8. Reheat + current-NO invalidation.
9. HKO evidence adapter.

## Acceptance / Dale Proof

Ремонт нельзя объявлять завершённым, пока не доказано:

1. один station-day имеет один capital ledger и не суммирует overlapping
   стратегии;
2. accepted receipt невозможно стереть поздним rejection;
3. causal upgrade создаётся только из settlement-authorized evidence;
4. operational-only source не может создать reached/official position;
5. TP уменьшает shares и повторно не реализуется;
6. official settlement, realized TP и open mark выводятся отдельно;
7. market и limit policies не складываются;
8. старые positions продолжают closeout-only сопровождение;
9. live/orders/risk/Telegram остаются false;
10. unit tests, focused integration suite, registry validation, runtime identity
    и server canary проходят без изменения старых activation boundaries.

## Метрики следующей независимой когорты

- candidates seen / executable / accepted / upgraded / rejected по точной
  причине;
- correct-bucket rate до repricing;
- realized paper TP отдельно от open mark и official settlement;
- capital deployed и PnL без крупнейшего winner;
- winner concentration;
- non-markable positions;
- source conflicts и quarantined candidates;
- missed correct bucket из-за slot lock — целевое значение0;
- duplicate economic exposure — обязательное значение0.

## Решение

Следующая реализация — **не новый цикл и не новая модель**. Это один
архитектурный `Unified Opportunity Lifecycle v2`, использующий существующие
execution, adaptive minimum, lag и Cycle6 observers. Модельные step-skip/reheat
идеи остаются отдельными shadow-когортами и начинают работу только после
закрытия P0/P1 цепочки.
