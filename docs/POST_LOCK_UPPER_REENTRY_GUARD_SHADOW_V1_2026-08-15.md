# POST_LOCK_UPPER_REENTRY_GUARD shadow v1

## Назначение

Отдельная forward-only линия проверяет повторяющийся PSF-паттерн: после того
как settlement-authorized максимум уже попал в точную корзину, рынок запер эту
корзину около 100%, а температура начала снижаться, Cycle 4 иногда снова
открывает ровно следующую верхнюю корзину как дешёвый tail.

Линия не меняет Cycle 4, не отменяет позиции и не создаёт ордера. Она только
фиксирует контрфактическое решение
`WOULD_QUARANTINE_POST_LOCK_UPPER_REENTRY` и позже сравнивает его с official
hold исходом исходной Cycle 4 позиции.

## Frozen guard

Все условия обязательны одновременно:

- чистый GREEN settlement-authority receipt без source conflict;
- candidate — ровно следующая listed bucket после authorized maximum;
- entry, authority и immutable atomic book имеют один generation id;
- bid достигнутой YES-корзины не ниже 90%, bid depth не ниже $1;
- current temperature ниже authorized maximum минимум на 1°C;
- с timestamped high-water observation прошло не меньше 30 минут.

Поэтому ранний pre-reached переход не блокируется. Если корзина ещё не
market-locked, нагрев/охлаждение не доказаны или максимум слишком свежий,
решение остаётся вне guard.

## Generation integrity

Cycle 4 lab тяжелее atomic publisher и может закончить обработку уже после
смены `latest.json`. Observer не ослабляет identity check: он выбирает
immutable gzip archive
`outputs/atomic_probability_passport/archive/<lab_generation>.json.gz`.
Если exact archive отсутствует, новая entry group не поглощается и линия ждёт.

## Accounting

- Старые entry groups baseline-исключены activation boundary.
- Guard — counterfactual и не складывается с Cycle 4, terminal receiver или
  pre-reached flip.
- Official delta равна минус official-hold PnL исходной позиции: сохранённый
  проигрыш положителен для guard, пропущенный winner отрицателен.
- Realized TP Cycle 4 не смешивается с этим official-hold сравнением.
- Отчёт показывает капитал исходных entries, closes/pending, largest case и
  результат без largest case. Promotion запрещён; `profit_proven=false`.

## Activation и проверка

- Server68 activation boundary: `2026-08-14T21:02:40.481949+00:00`.
- Первый интегрированный generation:
  `97f27de0-c079-4bfc-90c6-cd682b5dd19c`.
- Preexisting entries не начислены; initial `would_quarantine=0`.
- Server identity после canary: `PROVEN 198/198`.
- Live, orders, risk и Telegram для линии отсутствуют/выключены.

Прибыльность ремонта пока `NO_EVIDENCE`: нужны минимум 20 независимых
official closes и положительный guard delta, в том числе без крупнейшего
положительного случая.
