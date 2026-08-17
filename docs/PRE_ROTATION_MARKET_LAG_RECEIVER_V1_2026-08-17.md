# Pre-rotation market-lag receiver v1

## Зачем

Этот слой проверяет отдельный edge: settlement-authorized станция уже подняла
суточный максимум в новую корзину, но рынок ещё продолжает держать лидером
старую корзину. Это не новая модель финального Tmax и не замена Cycle 6.

## Frozen causal entry

- только данные после новой activation boundary;
- чистая settlement authority, station/date/event/token identity и
  generation-aligned atomic book;
- фаза до/во время ожидаемого пика и `HEATING_CONTINUES`;
- target — ровно уже достигнутая корзина (offset 0);
- прежний рыночный лидер остаётся лидером в текущем снимке;
- target ещё не пересёк свой предыдущий ask, то есть rotation не наступила;
- causal ask 1–20¢, полный paper `$10 VWAP`, глубина и minimum order;
- один экономический риск на station/date, без реальных ордеров.

## Что измеряем потом

- верхнюю границу задержки от frozen entry до первого доказанного
  trade-through target;
- исполнимый open mark;
- TP25/TP50/TP90 только при полной bid-depth;
- официальный исход по settlement-authorized daily maximum.

Official settlement, realized paper TP и open mark выводятся раздельно.
Контур экономически пересекается с station-jump, Cycle 4/6 и reached receiver,
поэтому подключён к общему station/date/token dedup и не складывается с ними.

## Критерий решения

До 20 независимых official closes и 10 causal pre-rotation windows слой имеет
статус `COLLECTING`. Даже после порога автоматическое продвижение запрещено;
прибыль проверяется также без крупнейшего winner. Development replay не может
считаться validation evidence.

Live trading, orders, risk, Telegram и decision influence выключены.
