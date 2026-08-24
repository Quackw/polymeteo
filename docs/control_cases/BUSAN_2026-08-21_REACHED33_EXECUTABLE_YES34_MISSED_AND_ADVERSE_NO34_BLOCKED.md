# Пусан / RKPK — 2026-08-21, достигнутые 33°C и упущенная YES34

Paper/shadow forensics only. Кейс не разрешает live-сделки и не меняет формулу,
корзину, размер, owner, риск, ордера или Telegram.

## Проверяемое утверждение

**Утверждение:** после подтверждённых 33°C Polymeteo мог причинно и исполнимо
рассмотреть YES34 до основной рыночной переоценки.

**Вердикт: PROVEN.** Оперативный источник на расчётной станции RKPK получил
новый максимум 33°C в `01:52:56Z`; строгая история той же станции позже
подтвердила 33°C. В `02:20:48Z` YES34 имел bid/ask `8/18¢`; $1 исполнялся в
5.5 shares и проходил обязательный минимум 5. Однако основной владелец не открыл
и не заменил позицию на YES34. К `05:20:51Z`, ещё до оперативного receipt 34°C,
YES34 уже стоил `89/94¢`.

## Что произошло

- Быстрый путь `RKPK:9:KR` последовательно сохранил 29→30→32→33→34°C.
- Переход 30→32 произошёл между опросами; отдельное время 31°C быстрым путём не
  доказано, но строгая почасовая история позже сохранила 31°C в 09:00 KST.
- 33°C были непосредственно получены системой в 10:52:56 KST.
- После 33°C рынок ещё оставлял исполнимую YES34 около 18¢.
- Прогнозные модели продолжали держать дневной максимум около 29–30°C и давали
  почти нулевую вероятность 34°C, несмотря на уже достигнутые 33°C.
- Поздний калибровочный контур только в `05:23Z` оценил вероятность следующего
  градуса примерно в 48.9%, когда YES34 уже стоил около 90¢.
- В тот же поздний момент появился противоположный кандидат NO34. Он не стал
  позицией: gate заблокировал его, потому что station-day уже принадлежал старой
  YES30.

## Хронология

| UTC / Пусан | Погода | YES34 | Действие |
|---|---|---|---|
| `00:22Z` / 09:22 | fast source max30 | около 5¢ ранее в 00:20 | дальняя корзина без причинного основания |
| `00:49Z` / 09:49 | fast source перескочил 30→32 | ask8¢, 12.5 shares/$1 | reached32, но прогнозы всё ещё около30 |
| `01:52:56Z` / 10:52:56 | получен новый max33, observed01:46:45Z | ближайший сохранённый causal book следует после receipt | возникает exact-next YES34 |
| `02:20:48Z` / 11:20:48 | running max33, ясно, стадия `STALLING` | bid/ask8/18¢; 5.5 shares/$1 | причинный исполнимый вход не создан |
| `04:25:49Z` / 13:25:49 | max33, облачность BKN, день нестабилен | bid/ask10/20¢; ровно5 shares/$1 | последнее дешёвое окно; модель всё ещё занижает максимум |
| `05:20:51Z` / 14:20:51 | max33, current33 | bid/ask89/94¢ | рынок уже выбрал34; поздний NO34-кандидат заблокирован owner gate |
| `05:27:50Z` / 14:27:50 | fast receipt max34, observed05:26:38Z | около90¢ | оперативное reached34 пришло после переоценки |
| `05:35:07Z` / 14:35:07 | strict history впервые получает строку34 в 14:00 KST | около90%+ | подтверждение ещё позже |

## Сверка контуров

Проверены основные доступные контуры; их полный исторический universe не
установлен, поэтому отсутствие ограничено проверенными поверхностями.

| Контур | Сторона / корзина | Статус | Класс результата |
|---|---|---|---|
| operator experimental portfolio | YES30 | открыта с предыдущего вечера; 16.97 shares, cost $0.41953 | open state; latest executable mark absent |
| early forecast missed-opportunity | YES32 | исполнимый исследовательский кандидат в 01:56Z | observation/counterfactual, не позиция |
| reached-vs-next calibration | reached33 / next34 | создан только в 05:23Z, probability next≈48.9% | late observation |
| causal candidate ledger | NO34 | предложен около 05:20Z | blocked; position not opened |
| exposure conflict gate | owner YES30 | заблокировал NO34 из-за существующего owner | safeguard worked accidentally in favorable direction |
| edge receipt / canonical ledger | RKPK Aug21 | канонической карточки сигнала не найдено; только Aug22 no-signal control | delivery gap in checked journals |

Это `ECONOMIC_CONFLICT` на уровне намерений: старый YES30 owner и поздний
противоположный NO34 proposal. Финансово их складывать нельзя; NO34 не был
исполнен.

## Доказательства

- **PROVEN:** identity RKPK, Celsius, Asia/Seoul, reached path, 33°C receipt,
  strict confirmation, causal YES34 book 8/18¢ with 5.5 shares, later reprice,
  open YES30, blocked NO34.
- **PARTIAL:** 34°C отображается 99% и подтверждён текущей строгой intraday
  history, но официальный D+1 closeout ещё не опубликован.
- **NO_EVIDENCE:** realized TP по YES34, потому что позиции не было; official PnL;
  полный producer denominator.
- **CONTRADICTED:** предположение, что forecasts 29–30°C адекватно описывали
  оставшийся прогрев после уже достигнутых 33°C.

## Что сработало

- правильная station/date identity;
- оперативный источник сохранил ступени и 34°C;
- same-generation books сохранили исполнимость;
- minimum5 проходил в важном окне;
- single-owner gate не дал открыть вредный поздний NO34;
- никакие реальные ордера не отправлялись.

## Что требует будущего ремонта

Не добавлять фильтр и не покупать 34°C только потому, что она дёшево стоит.
Минимальная гипотеза: после свежего reached33 тот же frozen selector обязан
сразу создать видимую read-only карточку exact-next34 с probability, remaining
heat, book и конечным статусом. Если owner уже занят, должен появиться честный
replacement outcome, а не молчаливое исчезновение. Противоположный NO34 нельзя
разрешать по одному `STALLING/COOLING`, пока свежая оценка reached→next не
завершена.

Проверка только на следующих 5 независимых RKPK-днях. Успех: карточка ≤5 минут
после нового max, zero silent loss, min5/VWAP сохранены, entry по-прежнему не
блокируется аналитикой. Это наблюдательная гипотеза до отдельной activation
boundary.

## Learning fingerprint

- `case_id`: `busan-2026-08-21-reached33-executable-yes34-missed-adverse-no34-blocked`
- `failure_layer`: `model calibration / proposal delivery / replacement`
- `failure_mode`: `forecast floor dominated reached33; exact-next34 receipt was late or absent while adverse NO34 appeared near reprice`
- `weather_edge`: `available from reached33, not converted into canonical decision`
- `timing_edge`: `YES34 window existed for more than two hours after reached33 receipt`
- `execution_edge`: `proven at 18–20¢ with 5–5.5 shares per $1`
- `repair_hypothesis`: `mandatory immediate reached-to-next receipt plus ordered NO finality audit, read-only first`
- `repair_test_status`: `forward_shadow_required`

Скриншоты: SHA256 `a491f012...e953` и `96b2e9b4...a20b`.
