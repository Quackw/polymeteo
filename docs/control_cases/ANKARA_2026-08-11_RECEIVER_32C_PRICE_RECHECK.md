# Анкара / LTAC — 2026-08-11, receiver 32°C после price recheck

## Что проверяем

**Утверждение:** после того как причинный open-day источник уже удерживал
максимум `32°C`, у Polymeteo было исполнимое окно купить `YES 32°C` около
17–19¢ до вертикальной переоценки рынка, и экспериментальный reprice-контур
действительно его использовал.

**Вердикт: PROVEN для paper/shadow-входа и последующей рыночной
переоценки.** `STATION_JUMP_LAG` открыл две зеркальные paper-позиции по
средней цене `17.142857¢`: `HOLD_OFFICIAL` и `REPRICE_TP25`. TP25 закрылся с
результатом `+$0.30537` после затрат; HOLD позднее имел исполнимый mark
`+$4.73068` при bid `99¢`. Официальный settlement ещё не наступил, поэтому
выигрыш HOLD и итог `32°C` остаются `NO_EVIDENCE`.

Статус: `captured by experimental paper lab / not a live trade`. Live,
orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-4ee67676-de5f-41c2-aa95-ef7017d1f08c.png` | Поздний рынок показывает `32°C` около 97%, соседи почти обнулены | Observed / high; не settlement |
| Скрин `codex-clipboard-2dfdc988-7e5f-4e5e-a557-1f3bc7fc271a.png` | `31°C` долго торговался около 40–50%, поздно дважды доходил примерно до 80% и обнулился | Observed / high; точный cursor time неизвестен |
| Server68 ladder и v12 decision journal | Времена источника, bucket probabilities и двусторонние книги LTAC | Corroborated / high |
| Server68 jump observations | Начальный jump 31→32 был обнаружен за секунды; текущий 32°C тогда не прошёл min-order | Corroborated / high |
| `weather_reprice_strategy_lab_v1` state | Точный entry, fee, shares, TP25 close и HOLD mark | Corroborated / high |
| Official closeout passport | `source_finalized=false`, причина `station_day_registered_closeout_not_due` | Corroborated / high |

Скриншоты сделаны `2026-08-11T13:21:18Z` и `13:21:32Z`
(`16:21` в Анкаре). Это время снимка, а не входа. Часовой пояс шкалы
Polymarket неизвестен и не используется как доказательство.

## Временная цепочка

Станция `LTAC`, `Europe/Istanbul` (UTC+3), единица `C`, правило
`nearest_integer`.

| UTC / Анкара | Причинно доступная погода | Книга | Решение |
|---|---|---|---|
| 11:51:50 / 14:51:50 | WU fast впервые фиксирует running max `32°C` | — | Новый station max причинно известен |
| 11:54:02 / 14:54:02 | Jump atomic получен через ~11 секунд после capture | `YES 32`: ask `37¢` | Правильно `OBSERVATION_ONLY`: $1 даёт меньше min 5 акций |
| 11:59:10 / 14:59:10 | current=max=`32°C`, source age 3.47m | `YES 32`: ask `28¢`, снова меньше min | Модель выбирает дешёвый `YES 34`, receiver неисполняем при $1 |
| **12:25:17 / 15:25:17** | WU fast удерживает max `32°C`; exact-history пока показывает 31°C, конфликт явно provisional | — | Operational open-day contract остаётся PROVEN, но риск расхождения сохранён |
| **12:25:44 / 15:25:44** | Тот же доказанный high-water, current `31°C` | **bid `16¢`, ask `17¢`, avg $1 `17.142857¢`, 5.8333 shares, min 5, ask depth ~$949.94** | **Reprice lab открывает `YES 32` в HOLD и TP25** |
| 12:34 / 15:34 | max `32°C` сохраняется | bid `18¢`, ask `19¢`, 5.263 shares | Повторное исполнимое окно |
| 12:51:18 / 15:51:18 | Причинный факт не изменился | exit avg bid `24¢` | TP25 закрыт: **`+$0.30537`** после fee |
| 12:55 / 15:55 | Рынок принимает новый максимум | bid `97¢`, ask `99¢` | Основная переоценка уже произошла |
| 13:51 / 16:51 | Official closeout всё ещё pending | bid `99¢` | HOLD mark **`+$4.73068`** после затрат |

Позднее exact-history также подтвердил running max `32°C`, но это позднее
подтверждение нельзя переносить назад в решение 12:25. На входе система
опиралась на разрешённый fast open-day high-water и честно сохраняла
расхождение с provisional exact summary.

## Что было с 31°C

`YES 31°C` был старым receiver, пока LTAC удерживал максимум 31°C. Поэтому его
рост к 70–80% на втором скрине имеет физический смысл: рынок пытался объявить
день завершённым на 31°C. После causal print `32°C` exact-bucket `31°C` уже не
мог выиграть; позднее обнуление — реакция на новый максимум, а не отдельная
выгодная сделка задним числом.

## Что система сделала хорошо

1. Jump-снимок сработал быстро и не купил `32°C` по 37¢, когда $1 не проходил
   минимальный размер.
2. Price-only recheck не требовал нового weather jump: когда ask упал до 17¢,
   тот же high-water был переоценён и receiver был открыт.
3. Entry был проверен по реальной книге: fill, min-order, spread, depth и fee.
4. Две заранее заданные exit-политики дали честное сравнение: TP25 забрал
   маленький плюс, HOLD сохранил большой переворот.

## Где всё ещё ошибка

Одновременно single-choice/model lanes продолжали покупать `YES 33°C` по 4¢
и `YES 34°C` примерно по 0.5–1¢. После достигнутого 32°C raw expected value
дешёвых tails был больше receiver EV, поэтому argmax предпочитал лотерею. По
поздней книге эти позиции имели marks около `-$1.01` и `-$0.96` на $1.

Это не фильтр, который запретил хороший вход: хороший вход был взят. Оставшийся
дефект — **портфельное ранжирование**: reached receiver и недоказанные upper
tails смешиваются как равноправные кандидаты, а дешёвая цена tails раздувает
сырой EV.

## Альтернативные объяснения

1. **Это один случайный thin-book print.** Против: 17–19¢ повторялись, книга
   была двусторонней, $1 проходил min-order, ask depth была сотни долларов.
2. **WU fast 32°C мог быть ошибкой.** На входе это был реальный риск: provisional
   exact summary держал 31°C. Контракт сохранил конфликт; позднее exact-history
   подтвердил 32°C. Поэтому weather edge был причинным, но не безрисковым.
3. **97% на скрине уже доказывает победу.** Нет: official source ещё не
   finalized, и market price не равна settlement.
4. **Нужно было обязательно закрыться на максимуме.** Нет: максимум известен
   только задним числом. Честны только заранее зафиксированные TP25 и HOLD.

## Три преимущества

| Преимущество | Статус | Доказательство | Остаточный риск |
|---|---|---|---|
| Weather edge | yes, provisional | fast same-station max `32°C`, позже подтверждён exact-history | в момент входа exact summary ещё показывал 31°C |
| Timing edge | yes | вход 12:25, вертикальная переоценка около 12:55 | около 30 минут окна |
| Execution edge | yes | avg 17.142857¢, 5.833 shares ≥ min 5, двусторонняя книга, fee/depth | масштаб $10 имеет slippage |

## Ограниченные контрфакты

- Фактический paper TP25 на $1: `+$0.30537`.
- Фактический HOLD mark на $1 при bid 99¢: `+$4.73068`; это ещё не realized.
- Сохранённый $10 book replay для HOLD даёт mark `+$42.65627`, а для раннего
  TP25 — только `+$0.90050` из-за depth/slippage. Это counterfactual, не сделка.

Нельзя умножать $1 результат линейно: книга уже показывает, что $10 исполнялся
бы по другой средней цене.

## Связь с прошлыми случаями

Ближайшие механизмы:

- `busan-2026-08-11-price-only-dislocation-31c`: price упал, но старый observer
  не пересчитал случай;
- `moscow-2026-08-11-multi-degree-receiver-26c`: reached receiver был дешёвым,
  но не попал в WU-only jump route и проиграл tail argmax;
- `MOSCOW_UUWW_19C_RECEIVER_BUCKET_LOW_ENTRY_MAY25`: ранний receiver-lag
  контроль.

В узком Aug11 cohort `3 matching / 3 comparable reviewed` случая показывают
разрыв между reached receiver и upper-tail ranking. Только Анкара `1/3`
доказанно захвачена новым experimental reprice-контуром. Busan и Moscow
остались пропусками по разным причинам. Это поддерживает repair-направление,
но не доказывает прибыльность стратегии.

Learning fingerprint:

- `case_id`: `ankara-2026-08-11-receiver-32c-price-recheck`
- `weather_regime`: station maximum jump / provisional source divergence
- `information_trigger`: WU fast high-water 31→32°C
- `failure_layer`: portfolio ranking, not receiver capture
- `failure_mode`: raw-EV upper-tail dominance after reached bucket
- `opportunity_status`: captured by experimental paper lab
- `weather_edge`: yes, provisional
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: proven paper entry / official outcome pending
- `repair_hypothesis`: reached-receiver lane separated from upper-tail lottery
- `repair_test_status`: supported_by_one_forward_case

## Следующий честный тест

Не менять формулу по одному победителю. Продолжать уже действующий mirrored
forward cohort:

1. Отдельно учитывать reached receiver, current+1 и current+2, не давать tail
   argmax скрывать receiver.
2. После initial min-order reject повторять receiver при каждом существенном
   price move, пока causal high-water свеж и identity/date/unit совпадают.
3. Сравнивать `HOLD_OFFICIAL`, `TP25` и `TP90/95` на одном entry group.
4. Набрать минимум 20 независимых official station-days и показать total PnL,
   mark, capital, missing marks и результат без крупнейшего случая.
5. Отдельно посчитать source-divergence subgroup, потому что fast/exact конфликт
   может превратить красивый receiver в ложный факт.

До official серии не продвигать стратегию в live и не ослаблять source,
identity, fill или min-order gates.

## Статус

`paper entry PROVEN / repair behavior supported / official outcome pending`.
