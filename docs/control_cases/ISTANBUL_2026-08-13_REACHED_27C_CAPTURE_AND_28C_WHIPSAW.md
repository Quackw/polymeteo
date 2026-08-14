# Стамбул / LTFM — 2026-08-13, достигнутые 27°C пойманы до позднего движения

## Проверяемое утверждение и вердикт

**Утверждение:** система причинно увидела достигнутые `27°C`, могла исполнить
YES 27 до позднего рыночного движения и действительно открыла бумажный вход.

**Вердикт: PROVEN для paper-entry и исполнимых paper-exit; официальный winner
пока UNPROVEN.** LTFM settlement-authorized max сменился `26→27°C` в первой
согласованной генерации `06:15:54Z`. В `07:40:37Z` (`10:40` Стамбул) точная
книга дала bid/ask `15/19¢`, `$1` купил `5.26315789` shares и прошёл minimum
size `5`. Три исследовательские семьи независимо выбрали этот же token, но это
одна физическая возможность и их PnL нельзя складывать. На снимке в `12:34Z`
27°C уже отображается около `94%`.

Официальный closeout на `12:37:21Z` ещё отвечал
`station_day_registered_closeout_not_due`, поэтому UI `94%` нельзя называть
официальным settlement.

## Источники и градация доказательств

| Источник | Что подтверждает | Grade |
|---|---|---|
| Polymarket screenshot, SHA256 `1fbe854f…` | Долгий режим 27/28 около 50/50, поздний whipsaw и 27°C около94% | displayed / medium |
| Architecture observations server68 | Exact LTFM/date/C identity, settlement max, phase, probability, exact-generation books | corroborated / high |
| Reprice strategy lab state | entry receipts, policy exits, fees, shares and current executable mark | corroborated / high |
| Official closeout passport | День ещё не due; official max и market settlement отсутствуют | corroborated / high |

## Временная реконструкция

Время ниже сначала UTC, затем локальное `Europe/Istanbul` (`UTC+3`).

| Время | Погода / источник | Рынок | Решение |
|---|---|---|---|
| 00:01 / 03:01 | authorized max26; до expected window; heating limited | YES27 `50/53¢`; P27 `51.53%`; отрицательный after-cost edge и `$1<5` shares | 27 правильно не открыт |
| 00:21 / 03:21 | max26, но ранний fifth-layer уже кратко говорит cooling | дешёвый YES26 | ранняя `EARLY_RUN_MATCHED` линия держит YES26 по6¢; это остаточный adverse anchor, не сегодняшний успех |
| 06:15 / 09:15 | первая согласованная генерация с settlement-authorized max27 | точная книга продолжает колебаться | reached27 становится причинно известен системе |
| 07:30 / 10:30 | max27; expected peak window; cooling started | YES27 `18/24¢`; P27 `46.03%`; five-share adaptive entry $1.20, expected hold PnL `+$1.0558` | adaptive receiver PROVEN, но фиксированный `$1` ещё не проходит min5 |
| **07:40 / 10:40** | тот же max27 и cooling | YES27 `15/19¢`; `$1`, 5.263 shares, fee `$0.0405`, total `$1.0405`; expected hold PnL `+$1.3820` | **PEAK_TRANSITION, PRICE_RECHECK_REACHED и PERSISTENT_VALUE_TOP2 открывают paper YES27** |
| 07:40 / 10:40 | overshoot28 ещё не достигнут | YES28 `79/80¢`; P28 `49.39%`, отрицательный after-cost edge и min-order fail | дорогой overshoot правильно отклонён |
| 09:11 / 12:11 | max всё ещё27 | executable bid33¢ | TP25/TP50 закрываются: `+$0.638162` после всех расходов на `$1` entry |
| 09:50 / 12:50 | max27 сохраняется | executable bid45¢ | TP90 закрывается: `+$1.262791` после расходов |
| 10:35 / 13:35 | рынок всё ещё мечется между27/28 | отдельный YES28 открыт по20¢; NO28 был открыт по19¢ раньше | обе стороны дали торговые repricing exits; это whipsaw laboratory, не две совместимые hold-идеи |
| 12:36 / 15:36 | authorized max27; cooling; after expected window | YES27 bid/ask `90/97¢`; YES28 `2/7¢` | HOLD27 quick-exit mark `+$3.672662`; split-policy combined mark/realized equivalent `+$1.552947` |
| 12:37 / 15:37 | closeout not due | UI около94% | официальный результат ещё ожидается |

Точное observation-time первого LTFM print 27°C этим набором не восстановлено;
доказано время первой согласованной consumer-generation `06:15:54Z`.

## Что здесь произошло по сути

1. Рынок долго ставил примерно поровну на 27 и 28, причём 28 временами стоил
   70–80¢. Это был настоящий спор о ещё одном градусе, не очевидный winner.
2. Settlement-authorized LTFM уже удерживал 27°C. Когда cooling стал
   подтверждён, receiver27 имел смысл, а дорогой overshoot28 — нет.
3. Важная часть входа — не только правильный градус. При ask24¢ фиксированный
   доллар не проходил minimum shares. При ask19¢ тот же `$1` стал исполним.
4. Поздний график дважды почти «убивал» 27 и возвращал28. TP25/50 защищали
   часть результата; TP90 и HOLD сохранили больше движения.

## Учёт возможности без двойного счёта

- `weather edge`: **PROVEN** — exact LTFM max27, source authority GREEN.
- `timing edge`: **PROVEN** — cooling в expected peak window.
- `execution edge`: **PROVEN** — exact bid/ask, depth fill, min5, fee и shares.
- `paper trade captured`: **да**, одна физическая YES27 opportunity.
- `strategy labels`: три (`PEAK_TRANSITION`, `PRICE_RECHECK_REACHED`,
  `PERSISTENT_VALUE_TOP2`), но они купили один token в одну секунду; результаты
  не складывать как три независимые прибыли.
- `official settlement`: **pending**.

## Decision audit

### Что сработало

- settlement station и market identity совпали: `LTFM`, exact Celsius bucket27;
- evidence, timing и execution gates сошлись до финального движения;
- minimum-order-aware повторная проверка превратила неисполняемый `$1` при24¢
  в исполнимый `$1` при19¢;
- TP25/50/90/HOLD честно показывают trade-off, а не один выбранный задним
  числом выход;
- v4 operational indicator не подменил settlement authority.

### Что остаётся плохим

- ранний YES26 по6¢ остался adverse anchor и на последней книге имел bid0.1¢;
- позже был открыт YES28 по20¢, одновременно существовал NO28: исторические
  позиции созданы до prospective coherent-exposure boundary и остаются шумом;
- три семьи дублируют один физический YES27. Для рейтинга стратегий нужна
  дедупликация по station/date/token/entry-time;
- официальный результат пока не позволяет объявить HOLD winner.

## Альтернативные объяснения

1. **«Это видно только задним числом».** Опровергнуто для paper: запись входа
   `07:40:37Z`, exact ask19¢ и later exits сохранены до screenshot.
2. **«Надо было купить сразу при первом max27».** Не всегда: при ask24¢ `$1`
   не проходил minimum order; adaptive entry требовал `$1.20`.
3. **«Раз 27 достигнут, 28 уже невозможен».** Неверно: рынок и модель ещё
   оценивали overshoot28; преимущество появилось из сочетания reached27,
   cooling и цены, а не из одного факта достижения.
4. **«Три стратегии дали три прибыли».** Нет. Это коррелированные копии одной
   физической позиции; сравнивать можно политику выхода, не суммировать капитал.

## Связь с предыдущими кейсами

В широкой hand-reviewed когорте reached-bucket случаев до этого `4/5` имели
paper-исполнимое окно; Istanbul Aug11 был контрпримером с ask96¢. Этот кейс
делает частоту `5/6`, а число реально пойманных правильных receiver-контролей —
минимум `3/6` (Shanghai Aug12, São Paulo Aug11, Istanbul Aug13). Это малая
исследовательская серия, не доказательство прибыли.

LTFM cohort теперь `5 station-day`: два failed-upper, два late/underread
one-degree print и текущий нормально пойманный receiver27. Поэтому правило
«в Стамбуле всегда fade upper» по-прежнему запрещено; полезен именно
source/timing/price contract.

## Контрфактуалы и следующий paper-тест

- Вход при24¢ минимальными5 shares: положительный edge, но больший капитал.
- Вход при19¢: фактически пойман и исполним.
- Ожидание до screenshot: ask97¢, отрицательный after-cost edge и min-size fail.
- TP25/50: `+$0.6382`; TP90: `+$1.2628`; HOLD quick-exit mark:
  `+$3.6727` — сравнивать только после официального closeout и на всей когорте.

Не менять формулу по одному победителю. В существующей forward-когорте
фиксировать `REACHED_BUCKET_RECEIVER` и `PRICE_RECHECK_REACHED` с дедупликацией
физической exposure, отдельно считать ранний wrong-anchor26, upper28 и все
пять exit policies. Promotion — только после минимум 20 независимых
station-day и official closeouts.

## Learning fingerprint

- `case_id`: `istanbul-2026-08-13-reached-27c-captured-before-whipsaw`
- `weather_regime`: reached exact degree / cooling / one-degree overshoot risk
- `information_trigger`: settlement-authorized LTFM max26→27
- `market_behavior`: long 27/28 parity, repeated whipsaw, late 27 dominance
- `entry_mechanism`: min-order-aware price recheck at ask19¢
- `exit_mechanism`: executable TP25/50/90 and open HOLD mark
- `failure_mode`: residual early26 anchor, later upper28 exposure, duplicate
  strategy labels for one physical token
- `opportunity_status`: captured paper opportunity / official pending
- `repair_hypothesis`: preserve source-authorized reached receiver; deduplicate
  physical exposure and quarantine stale adjacent anchors prospectively
