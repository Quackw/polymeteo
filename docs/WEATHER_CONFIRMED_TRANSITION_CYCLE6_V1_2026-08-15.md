# Weather confirmed transition Cycle 6 v1 — 2026-08-15

## Что ремонтируется

Cycle 5 доказал причинную исполнимость exact-next входов, но его первый
forward-набор показал, что `HEATING_CONTINUES` и положительного expected edge
недостаточно: дешёвые верхние хвосты Guangzhou, Chengdu и Munich были приняты,
хотя следующий градус не был достигнут. Это не даёт права переписывать Cycle 5.

Cycle 6 — новая независимая paper/shadow гипотеза. Она сохраняет exact-next,
settlement-authority, causal `$1` book, market/limit alternatives и раздельные
TP/official/open-mark ledgers, но требует одновременно:

- `one_more_or_hotter_probability_given_snapshot >= 0.80`;
- исполнимую среднюю цену `$1` не ниже 10¢ и не выше 20¢;
- `HEATING_CONTINUES` до или внутри expected peak window;
- чистый same-generation settlement high-water;
- ровно следующую listed market bucket.

Нижняя граница 10¢ является market-confirmation, а не утверждением, что дорогая
корзина автоматически правильна. Она отсекает микролотереи, где модельная
вероятность и рынок расходятся на порядок. Верхняя граница 20¢ сохраняет
ценовую асимметрию.

## Честная граница доказательства

Пороги сформулированы после просмотра восьми Cycle 5 возможностей. На этом
development-наборе они оставили Warsaw, Los Angeles и Austin и исключили пять
остальных случаев. Это только проверка того, что правило адресует найденный
дефект; это **не validation evidence** и не прибыль.

Cycle 6 получает новую activation boundary, не импортирует Cycle 5 позиции и
не допускает backfill. Для review нужны минимум 20 независимых official closes,
10 causal pre-reprice receipts и положительный official PnL без крупнейшего
winner. Cycle 5 v2 переводится в closeout-only и продолжает TP/settlement уже
существующих пяти возможностей.

## Почему reached не стал заменой

Отдельный after-cost replay проверил 42 причинных frozen reached-vs-next
прогноза на immutable same-generation книгах. Калиброванная reached-логика дала
22 исполнимых входа и `+$4.02124`, но крупнейший winner дал `+$20.43670`; без
него результат `-$16.41546`. Поэтому reached-корзина не повышается в стратегию
и не подменяет Cycle 6.

## Safety и бухгалтерия

- paper/shadow only;
- decision influence, live, orders, Telegram и risk выключены;
- Cycle 4, Cycle 5, reached receiver и Cycle 6 не складываются;
- market и limit — альтернативы;
- full-position TP и split ledger — альтернативы;
- official settlement, realized TP и open mark разделены.

## Immediate causal TP v1 — prospective execution layer

Cycle 6 selection remains frozen.  A separate observer compares future Cycle 6
entries against full-position `TP25`, `TP50`, and `TP90` exits on the first
later causal book with enough visible bid depth.  These exits do not wait for
the settlement source to confirm that the target degree was reached: market
execution is the claim being tested, while settlement authority continues to
own bucket identity and official HOLD.

Initialization creates a new activation boundary and records every Cycle 6
opportunity already present at that moment as excluded baseline.  The existing
Helsinki and Shenzhen entries therefore remain only in the original Cycle 6
ledger and cannot be replayed into immediate-TP wins.  Market and limit are
alternative executions; TP25/50/90 are alternative full-position exits; the
new observer is not additive with Cycle 6 HOLD, target-gated TP, split ledgers,
or another strategy.

Review requires at least 20 new forward market entries, 10 realized immediate
TP exits, positive after-fee TP25 PnL, and positive TP25 PnL without the largest
winner.  The observer remains paper/shadow-only and cannot promote a model,
send orders, change risk/live settings, or use Telegram.

At the same boundary, the losing `terminal_reached_receiver_shadow_v1` line is
installed in closeout-only mode.  Its existing positions and official
settlements are preserved, but it cannot create another paper entry.  The
non-monetary reached-vs-next calibration remains active because it measures
forecast discrimination and does not add economic exposure.
