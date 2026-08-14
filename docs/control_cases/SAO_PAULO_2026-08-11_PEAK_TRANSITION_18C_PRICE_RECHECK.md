# Сан-Паулу / SBGR — 2026-08-11, PEAK_TRANSITION и возврат YES 18°C

## Что проверяем

**Утверждение:** после того как причинный источник SBGR уже удерживал дневной
максимум `18°C` и peak-timing подтвердил начало охлаждения, рынок повторно
уронил `YES 18°C` до исполнимых `10¢`; новый experimental reprice-контур
увидел это окно, открыл paper-entry до вертикальной переоценки и честно
сравнил HOLD/TP25/TP50/TP90/split на одном входе.

**Вердикт: PROVEN для причинного paper-entry, книг и рыночных выходов.**
`PEAK_TRANSITION` открыл `YES 18°C` в `17:10:34Z` по средней цене `10¢` за
$1, когда $1 давал `10` акций при minimum `5`. TP25 закрылся с
`+$0.48094`, TP50 с `+$0.60611`, TP90 с `+$8.66977`; HOLD позднее имел
исполнимый mark `+$8.74520`. Это не пять независимых сделок, а один entry
group, размноженный на пять заранее заданных exit-политик.

Официальный WU closeout и settlement рынка ещё не завершены. Поэтому
`18°C ≈98%` на скрине и HOLD mark — не официально реализованная прибыль.
Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Пользовательский скрин `codex-clipboard-ce927a19-d95c-4fee-8426-2967b1248b36.png` | Поздний рынок показывает `18°C 98%`, `17°C/19°C` ниже 1%; до финального скачка у 18°C был глубокий повторный провал | Observed / high; не доказывает fill или settlement |
| 184 сохранённых atomic passports SBGR за 00:01–18:15Z | Погода, causal high-water, bucket probabilities и реальные книги по одному generation contract | Corroborated / high |
| `peak_timing_shadow_v2` и trigger-context лаборатории | `COOLING_STARTED` причинно существовал до paper-entry | Corroborated / high |
| `weather_reprice_strategy_lab_v1` state/latest | Entry, fee, min-order, пять exit-политик, paper closes и marks | Corroborated / high |
| WU intraday proof | Exact history позже удержал `18°C`, observed `18:00Z`, first receipt после входа | Corroborated / medium для поздней проверки; не переносится назад |

PNG сохранён `2026-08-11T18:03:37Z` по filesystem metadata. Это время
снимка, а не точное время нарисованного движения; причинная шкала ниже
использует только серверные UTC stamps.

## Контракт

- Город: Сан-Паулу.
- Станция: `SBGR`.
- Часовой пояс станции: `America/Sao_Paulo` (`UTC-3` на дату рынка).
- Единица: `C`.
- Корзины: exact degree, `nearest_integer`.
- Графически лидирует `18°C`; официальный исход pending.

## Причинная временная шкала

| UTC / Сан-Паулу | Погода и модель, известные тогда | Книга YES18 | Действие |
|---|---|---|---|
| 12:31 / 09:31 | current/max `15°C`; P18 `20.84%` | avg $1 около `12.23¢` | Другая семья открывает дешёвый reached `YES15`; это отдельная будущая потеря, не вход18 |
| 13:01 / 10:01 | max поднимается до `16°C`; P18 `26.61%` | avg $1 `12.23¢` | До 18°C ещё два градуса; reprice18 не авторизован reached-bucket логикой |
| 14:51 / 11:51 | station current/max `17°C`; P18 `43.13%`, P19 `19.97%` | bid/ask `21/24¢`, но $1 даёт только `4.1667` акции `< min5` | Правильно нет $1 входа |
| **16:00:51 / 13:00:51** | fast same-station source впервые удерживает max `18°C`; source observation `15:52:24Z`; P18 `40.2848%`, P19 `43.5126%` | bid/ask `36/46¢`; $1 только `2.17` акции | Новый градус доказан, но цена выше вероятности и minimum не пройден |
| 16:40:55 / 13:40:55 | current `17°C`, retained max `18°C`, `COOLING_STARTED` | bid/ask `49/56¢` | Peak transition сформирован, но книга всё ещё не даёт положительный entry |
| **17:10:34 / 14:10:34** | тот же max `18°C`, cooling proof и P18 `40.2848%` сохраняются | **bid/ask `6/10¢`; $1 avg `10¢`, 10 акций, min5 пройден** | **`PEAK_TRANSITION` открывает один entry group YES18 в пяти exit-политиках** |
| 17:45:53 / 14:45:53 | причинный максимум не изменился | avg exit bid `15.929¢` | TP25 закрыт: **`+$0.48094`** после всех затрат |
| 17:50:53 / 14:50:53 | то же состояние | avg exit bid `17.224¢` | TP50 закрыт: **`+$0.60611`** |
| **17:55:53 / 14:55:53** | рынок принимает 18°C | avg exit bid `97.28¢` | TP90 закрыт: **`+$8.66977`** |
| 18:15:52 / 15:15:52 | operational max18; WU exact receipt теперь также удерживает18 | bid `98¢` | HOLD executable mark **`+$8.74520`**; split mark `+$4.61650` |

Ключевой момент: вход не был восстановлен задним числом. Он записан через
~30 минут после causal cooling trigger и через ~45 минут после operational
print18, ровно в сохранённой книге, где цена повторно упала до 10¢.

## Почему это именно нужный нам механизм

Это не угадывание корзины с утра. Последовательность была такой:

1. Станция физически достигла 18°C.
2. После максимума current снизился до17°C и timing подтвердил охлаждение.
3. Несмотря на это, рынок на несколько минут снова оценил18 только в10¢.
4. Price recheck пересчитал тот же reached bucket по свежей книге, а не ждал
   нового погодного jump.
5. After-cost edge был большим: `10 * 0.40284805 - 1.045 = +$2.98348`
   ожидаемого settlement PnL на $1 contract replay.
6. Реальный bid затем дал проверяемые заранее определённые выходы.

Именно price-only повторная оценка после подтверждённого weather/timing state
отсутствовала в Пусане, Джидде, Чунцине и Хельсинки. В Сан-Паулу новый контур
сделал то, ради чего ремонтировался.

## Исполнимость и масштаб

### Бюджет $1

- entry bid/ask: `6/10¢`;
- average ask: `10¢`;
- shares: `10`;
- minimum order: `5`, пройден;
- entry fee: `$0.045`;
- total cost: `$1.045`.

### Бюджет $10 — сохранённый counterfactual book replay

Цена не масштабируется линейно:

- average ask: `12.459839¢`, а не10¢;
- shares: `80.257857`;
- entry fee: `$0.43770`;
- total cost: `$10.43770`;
- TP25 replay: `+$0.12420`;
- TP50 replay: `−$0.45588`;
- TP90 replay: `+$63.61227`;
- liquidation около bid98¢: `+$67.88447`.

Это хорошо показывает, почему TP25/50 почти уничтожают ценность большого
переворота, а TP90/HOLD её сохраняют. Но $10 числа — counterfactual replay,
не фактические paper positions и не обещание будущей прибыли.

## Что ещё в этом же городе было плохим

Нельзя объявлять всю архитектуру победившей по одному красивому входу:

- `EARLY_RUN_MATCHED` открыл `YES14` 10 августа по `1.435647¢`;
- `STATION_JUMP_LAG` открыл `YES15` в 12:31Z по `1¢`;
- к текущему срезу у этих книг нет доказанного exit bid, а максимальные
  зафиксированные PnL всё ещё отрицательны (`−$0.77694` и `−$0.85948`).

Значит receiver/reprice repair сработал, но ранние дешёвые tail/reached
семьи всё ещё производят шум. Их нельзя складывать с выигрышным entry group
как один «результат стратегии» и нельзя размноженные exit-линии считать
независимыми сделками.

## Сравнение пяти выходов одного входа

| Политика | Статус | Результат на $1 entry group |
|---|---|---:|
| TP25 | closed paper | `+$0.48094` |
| TP50 | closed paper | `+$0.60611` |
| TP90 | closed paper | **`+$8.66977`** |
| HOLD_OFFICIAL | active, mark only | **`+$8.74520`** |
| SPLIT 50% TP25 + 25% TP90 + 25% HOLD | active | `+$4.61650` current total mark |

TP90 почти повторил HOLD и уже зафиксировал результат до official settlement.
В этом конкретном кейсе это сильная поддержка идеи держать часть позиции до
90/95%, а не закрывать весь winner на первом TP25.

## Альтернативные объяснения

1. **Тонкая книга нарисовала ложный 10¢.** Против: книга двусторонняя,
   $1 полностью исполнялся, 10 акций превышали minimum5, а state сохранил
   generation, fee и fill. Масштаб $10 отдельно учитывает slippage.
2. **18°C стало известно только после финального скачка.** Нет: operational
   source удерживал18 с16:00Z; entry был17:10Z. Поздний WU receipt не
   используется как причинное оправдание входа.
3. **Это просто удача рынка.** Возможно на уровне одной сделки. Поэтому
   механизм подтверждён как захват окна, но его прибыльность ещё не доказана.
4. **Нужно всегда ждать TP90.** Нет: без официального denominator это
   winner-selection. Этот кейс лишь доказывает, что заранее созданная TP90
   линия умеет не отрезать крупный winner.

## Три преимущества

| Преимущество | Статус | Доказательство | Остаточный риск |
|---|---|---|---|
| Weather edge | yes | same-station max18 до входа | final max мог позже стать19 |
| Timing edge | yes | cooling подтверждён до price collapse | окно около35–45 минут до скачка |
| Execution edge | yes for $1; replayed for $10 | exact fill, fee, min-order and depth-aware $10 replay | крупный размер имеет slippage |

## Повторяемость и статус ремонта

Ближайший forward-аналог — Анкара32: достигнутый receiver сначала был дорог/
не проходил minimum, затем price recheck поймал повторное дешёвое окно. Теперь
есть **2 независимых captured paper cases** этого направления: Анкара32 и
Сан-Паулу18. Официальные исходы обоих ещё pending, поэтому profitability
denominator остаётся `0 official`.

Хельсинки18, Пусан31, Джидда40 и Чунцин35 были ретроспективными пропусками до
полного receiver/recheck ремонта или при иной причинной границе. Сан-Паулу —
первое особенно чистое доказательство комбинации `reached max + cooling +
price collapse + TP90`.

**Ремонт: supported, не promoted.** Порогов по одному winner не меняем. В
forward cohort продолжаем заранее фиксировать HOLD/TP25/TP50/TP90/split,
official settlement, капитал, missing marks и результат без крупнейшей сделки.

## Learning fingerprint

- `case_id`: `sao-paulo-2026-08-11-peak-transition-18c-price-recheck`
- `station_icao`: `SBGR`
- `market_date`: `2026-08-11`
- `weather_regime`: reached daily max / afternoon cooling / late price collapse
- `information_trigger`: operational max18 plus causal COOLING_STARTED
- `failure_layer`: none for receiver capture; noise remains in early families
- `opportunity_status`: captured by experimental paper lab
- `weather_edge`: yes
- `timing_edge`: yes
- `execution_edge`: yes for $1
- `evidence_grade`: proven paper capture / official pending
- `repair_hypothesis`: reached-bucket price recheck after causal peak transition
- `repair_test_status`: supported_by_second_forward_case

## Следующий честный тест

1. Не менять формулу после одного крупного winner.
2. Считать один entry group один раз; exit policies — сравнение, не пять
   независимых сделок.
3. Дождаться official closeout SBGR и отдельно показать TP/HOLD official
   equivalence.
4. Набрать минимум20 независимых receiver/reprice station-days.
5. Публиковать total PnL, вложенный капитал, missing marks, worst case и
   результат без крупнейшего winner.
6. Ранние `EARLY_RUN_MATCHED`/`STATION_JUMP_LAG` tail-входы оценивать отдельно,
   чтобы один +$8.67 не скрывал системные мелкие убытки.

До этой серии не включать live и не ослаблять station/date/unit, freshness,
fill, min-order, fee или source-conflict gates.

## Статус

`paper reversal capture PROVEN / official outcome pending / repair supported`.
