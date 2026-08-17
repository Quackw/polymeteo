# Стамбул / LTFM — 2026-08-17, достигнутые 25°C куплены до рыночной ротации

## Что проверяем

**Claim:** frozen `pre_rotation_market_lag_receiver_v1` мог причинно и исполнимо
купить YES 25°C до того, как рынок перестал считать 26°C лидером.

**Вердикт: PROVEN.** После activation boundary слой открыл paper-позицию
YES 25°C в `09:41:02Z` по полному `$10 VWAP 11.6103¢`; подтверждённая ротация
появилась только в `10:02:51.773494Z`. Верхняя граница измеренной задержки —
`1309.773494 s` (21 минута 49.8 секунды). Поздний скрин показывает 25°C на 96%,
но официальный settlement ещё не закрыт.

## Доказательства

- Скрин `codex-clipboard-90b0b87f-4b76-4fde-a0ef-53fa496ebd72.png`, capture
  mtime `2026-08-17T13:40:57Z`, SHA-256
  `7249fa50cabd30486e7fcbe5359abc01e7391c4e3169532c8e9f6c73362533a6`:
  рынок Стамбула 17 августа, 25°C — 96%, 26°C — 6%, 27°C — <1%, ≤21°C — <1%.
- `server68:outputs/pre_rotation_market_lag_receiver_v1/state.json`:
  activation boundary `09:33:07.166347Z`; сигнал `09:41:02Z`; target 25°C;
  settlement-authorized max 25°C; `$10` полностью исполнены по 11.6103¢,
  86.1307 shares, fee `$0.44195`, total cost `$10.44195`.
- В момент сигнала прежний лидер 26°C имел bid 66¢; target 25°C имел текущий
  bid 6¢ и предыдущий ask 7¢. Market rotation ещё не была доказана.
- Тот же state фиксирует первое доказанное пересечение target в
  `10:02:51.773494Z`, затем TP25/TP50/TP90 receipts в `11:28:03Z`,
  `11:32:58Z`, `12:03:01Z`.
- Исполнимый open mark в `13:41:15Z`: `+$72.17094` после всех издержек на
  полном исходном размере. Это open mark, не official PnL и не сумма с TP.
- `server68:outputs/official_weather_closeouts/latest.json`: `NO_EVIDENCE`,
  причина `station_day_registered_closeout_not_due`; official maximum pending.

## Что происходило

| UTC / Стамбул | Что было известно тогда | Рынок / действие |
|---|---|---|
| 09:33:07 / 12:33 | Началась независимая frozen cohort | Никакие более ранние строки не считаются доказательством |
| 09:41:02 / 12:41 | LTFM уже settlement-authorized достиг 25°C; authority GREEN; target probability 12.00% | 26°C ещё лидер с bid 66¢; YES25 куплен paper market-taker: `$10`, VWAP 11.61¢ |
| 10:02:51 / 13:02 | Новый рыночный снимок | Впервые доказана ротация target; задержка ≤21:49.8 |
| 11:28–12:03 / 14:28–15:03 | Только последующие книги | Последовательно доказаны исполнимые TP25, TP50 и TP90 thresholds |
| 13:40–13:41 / 16:40–16:41 | LTFM retained high 25°C; официальный день ещё не закрыт | Скрин: 25°C 96%; исполнимый open mark +$72.17; не settlement |

Поздний исход не протекает назад в решение `09:41Z`: вход опирался на уже
достигнутую settlement-authorized корзину, чистую identity и книгу до ротации.

## Альтернативные объяснения

1. **Рынок с задержкой признал уже достигнутые 25°C — наиболее вероятно.**
   Слой зафиксировал 25°C и исполнимую книгу до первого trade-through.
2. **Обычная тонкая ротация/одна сделка — ослаблено.** Последующие TP receipts и
   большой исполнимый bid/open mark показывают не только визуальный тик графика.
3. **Скрин или UI несинхронны — возможно для точных 96/6%, но не меняет вход.**
   Causal entry, rotation и bid-depth взяты из timestamped atomic books.
4. **Settlement-station mismatch — не поддержано.** Event, station LTFM, local
   date, token и generation были атомарно связаны; official final всё ещё pending.

## Три преимущества

- **Weather edge: PARTIAL.** Система не угадывала финальный Tmax: она знала,
  что settlement-authorized LTFM уже достиг 25°C. Финальный official outcome
  пока отсутствует.
- **Timing edge: PROVEN.** Вход был за ≤21:49.8 до доказанной ротации рынка.
- **Execution edge: PROVEN.** Полный `$10 VWAP`, minimum order, fee и последующие
  bid-depth receipts сохранены.

## Что взяли и упустили

- **Взяли:** YES25 paper market entry по 11.61¢, 86.13 shares.
- **Сохранили движение:** TP25/50/90 evidence receipts присутствуют.
- **Open mark:** `+$72.17` после издержек, но остаётся отдельной строкой.
- **Official settlement:** pending; official PnL `$0` закрытых случаев.
- **Не складываем:** эта же station/date/token возможность пересекается с
  station-jump, reached receiver, Cycle 4/6 и другими observer-линиями.
- TP receipts фиксируют достижение исполнимых порогов, но текущая реализация не
  уменьшает shares и не считает отдельный cash-realized PnL; поэтому open mark
  нельзя складывать с TP как две прибыли.

## Связь с прошлыми случаями

- `istanbul-2026-08-13-reached-27c-captured-before-whipsaw`: тот же механизм
  reached bucket, но прежняя линия не давала чистого frozen lag measurement.
- `istanbul-2026-08-11-noaa-late-step-27c`: отрицательный контроль — полезное
  подтверждение пришло слишком поздно.
- Панама 16-Aug и Hong Kong 17-Aug: наблюдение существовало, но identity/source
  bridge не позволил превратить его в полноценную позицию.
- Джидда 17-Aug: ранний вход был, но lifecycle выбрал поздний rejected receipt.
  Стамбул — положительный контроль: отдельный lag receiver сохранил entry и TP.

Когорта самого lag receiver сейчас: `3` экономические возможности, но только
`1/3` имеет доказанное causal pre-rotation window; все TP25/50/90 принадлежат
этому одному случаю. Winner concentration — 100%, official closes — `0/3`.
Следовательно, механизм задержки доказан для Стамбула, устойчивый profit — нет.

## Проверка прежнего исправления

`pre_rotation_market_lag_receiver_v1` активирован `09:33:07Z`, до сигнала
`09:41:02Z`, поэтому кейс forward-only и может тестировать слой. Гипотеза
`settlement-authorized reached bucket before market rotation` — **supported**
одним причинным кейсом. Автоматическое продвижение запрещено.

Корректные safeguards сохранены: authority GREEN, station/date/event/token
identity, generation alignment, full VWAP, minimum size, fee и economic dedup.

## Следующий честный тест

- Продолжать frozen контур до 10 causal pre-rotation windows и 20 independent
  official closes.
- Показывать official settlement, TP receipts и open mark раздельно.
- Добавить фактический tranche/cash ledger для TP25/50/90: при срабатывании
  уменьшать открытые shares либо явно называть receipts `threshold_hits`, чтобы
  open mark не выглядел как прибыль поверх уже реализованных выходов.
- Решение по модели принимать только по official PnL, PnL без крупнейшего winner,
  вложенному капиталу и winner concentration.

## Learning fingerprint

- `case_id`: `istanbul-2026-08-17-pre-rotation-lag-25c-capture`
- `station_icao`: `LTFM`
- `market_date`: `2026-08-17`
- `weather_regime`: reached bucket / afternoon post-peak confirmation
- `information_trigger`: settlement-authorized LTFM max 25°C
- `failure_layer`: none for entry; reporting semantics partial
- `failure_mode`: none; TP receipt does not reduce open shares
- `opportunity_status`: captured and executable
- `weather_edge`: partial
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed entry/timing/execution; official pending
- `repair_hypothesis`: keep frozen lag receiver; add explicit TP tranche ledger
- `repair_test_status`: supported for lag receiver; forward_pending for profit

## Статус

**PROVEN causal lag entry / PROVEN execution / PROVEN TP threshold receipts /
official settlement pending / strategy profitability NOT PROVEN.**

Никаких live orders, risk или Telegram изменений не выполнялось.
