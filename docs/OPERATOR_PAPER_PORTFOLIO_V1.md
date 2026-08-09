# Operator Paper Portfolio v1

## Зачем он нужен

После ремонта строгий Airport Transition контур стал честно пропускать идеи,
для которых нет причинной калибровки стратегии или доказанной политики выхода.
Это не поломка writer-а: источник, стаканы и поколения продолжают собираться.
Проблема была операторской — хорошие исследовательские наблюдения оставались в
большом shadow JSON и выглядело так, будто система ничего не делает.

Новый слой не ослабляет строгий контур. Он показывает четыре уровня рядом:

1. `VERIFIED_PAPER` — позиции основного Airport контура, прошедшие все строгие
   gates.
2. `EXPERIMENTAL_PAPER` — отдельный versioned бумажный портфель. Источник,
   timing, atomic generation, свежий вход и положительная экономика доказаны,
   но калибровка конкретной стратегии или причинная exit policy ещё не доказана.
   Режим всегда явный: `REVERSIBLE_TAKER` требует свежий bid и глубину выхода;
   `HOLD_TO_SETTLEMENT` допускает свежий ask-only, но не обещает быстрый выход.
3. `MAKER_LIMIT_SHADOW` — рассчитанное лимитное намерение. Это не fill и не
   позиция; оно становится исполнимым paper-входом только после отдельного
   причинного снимка, доказывающего исполнение.
4. `REJECTED` — позиции не открываются; сохраняются только причины и примеры.

## Жёсткие границы

- Строгий Airport state и его формула не изменяются.
- Один экспериментальный риск на `station|market_date`.
- Несколько стратегий на одном token объединяются как гипотезы одной позиции.
- Строгая активная позиция всегда подавляет экспериментальную на тот же день.
- Вход использует фактические ask/depth/shares/fee из decision generation.
- Отсутствие bid больше не маскируется общим отказом: кандидат может попасть
  только в `HOLD_TO_SETTLEMENT`, с заблокированным капиталом и `NO_EVIDENCE`
  для quick-exit до появления точного bid.
- Mark использует только точный token, текущее atomic generation, свежий bid и
  достаточную глубину. Старый/missing bid остаётся `NO_EVIDENCE`.
- Издержки считаются один раз: expected PnL уже содержит entry fee; unwind
  берётся как максимум между прямыми exit+spread затратами и наблюдаемой
  round-trip потерей без повторного entry fee, затем добавляется один margin.
- Цена 99.9¢ не отсекается произвольным порогом: максимальная прибыль обязана
  покрывать fee и как минимум один фактический market tick. Иначе `REJECTED`.
- Realized PnL появляется только по официальному resolved token payout.
- Строгий и экспериментальный PnL не складываются.
- Live, orders, risk и Telegram trading actions недоступны этому слою.

## Что видно оператору

`outputs/operator_paper_portfolio_v1/latest.md` — короткий человеческий экран:
strict, experimental по режимам, maker intents, очередь официальных закрытий,
BROKEN health и остальные research-контуры без смешивания бухгалтерий.
`latest.json` — полный доказательный экран. `state.json` — отдельная
экспериментальная бухгалтерия. `journal.jsonl` — только открытия и официальные
закрытия; routine marks туда не пишутся.

## Pre-hit research lanes

The operator portfolio may derive two additional **experimental-only** rows
from retained Airport observations without changing the strict formula:

- `EXPERIMENTAL_PRE_HIT_NEXT_YES`: the next exact-degree YES remains visible
  while the station is still at/near its running maximum and cooling has not
  been established, even though the heating trajectory still lacks forward
  calibration;
- `PRE_HIT_NEXT_BUCKET_NO`: the NO of the next degree is evaluated before or
  inside the expected peak window, covering the observed Amsterdam/Cape Town
  pattern where continued heating skips past that exact bucket.

Both lanes still require causal source/timing, a complete probability surface,
fresh exact-token books, executable depth, fees/tick/spread accounting and a
positive conservative edge. They remain paper/shadow-only and cannot alter the
strict Airport selection, live trading, orders, risk, or Telegram actions.

Telegram не получает обычные experimental открытия или maker intents. В чат
попадают только редкая полностью прошедшая карточка, официальное закрытие или
критическое изменение health. Первый запуск считается baseline, поэтому старый
backlog не рассылается.

## Восстановление после временной регрессии источника

Исторический факт регрессии не стирается. Денежный gate остаётся в quarantine,
пока не появятся **два разных** причинных наблюдения после регрессии, оба не
ниже сохранённого station-day high-water. Повтор одного и того же observation
не считается второй проверкой. Consumer независимо перепроверяет timestamps,
значения и `decision_influence=false`; повреждённый recovery receipt остаётся
`NO_EVIDENCE`.

## Интерпретация результата

Наличие экспериментальной позиции не означает «хорошая сделка» и не обещает
прибыль. Оно означает: технический evidence/execution контракт полный, но
стратегическая гипотеза ещё проверяется. Отрицательный quick-exit mark не
скрывается. Для повышения стратегии в строгий контур нужны независимые
официальные закрытия, положительный результат после затрат без зависимости от
одного крупнейшего победителя и причинно доказанная политика выхода.

## Контрольные случаи и ремонт

- [Manila / RPLL — переворот 9 августа 2026](RPLL_MANILA_AUG9_FLIP_CONTROL_CASE_2026-08-09.md):
  доказанный research quick-exit `NO 29°C`, недоказанное окно переворота и заявка
  на event-driven atomic capture при новом station-day max.
