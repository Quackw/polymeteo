# Шэньчжэнь / ZGSZ — 2026-08-13, некупленные 36°C и stale-source ловушка 35°C

## Что проверяем

**Утверждение:** Polymeteo мог причинно и с положительным after-cost edge купить
YES36 до вертикального движения рынка.

**Вердикт: CONTRADICTED.** Ранние YES36 действительно были исполнительно
доступны примерно по `9–11.1¢`, но тогда run-matched probability составляла
только `7.64–10.13%`. Ask/average fill уже превышали вероятность до комиссии,
поэтому дисциплинированный вход не имел доказанного положительного edge.
Позже, когда P36 выросла до `12.94%`, ask уже был `36–44¢`, а `$1` давал меньше
minimum 5 shares. Вертикальный рыночный переход к 94–99.9¢ произошёл раньше,
чем Polymeteo получил свежий settlement receipt о 36°C.

При этом найден отдельный **PROVEN архитектурный дефект**: в `06:25:44Z`
legacy `PERSISTENT_VALUE_TOP2` купил paper YES35 по `0.2¢`, 500 shares, fee
`$0.0499`, total cost `$1.0499`. Settlement-станция Lau Fau Shan уже физически
напечатала 36°C в `05:00Z`, а рынок оценивал YES36 в `90/94¢`; система увидела
receipt36 только в `07:45:07Z`. Вход35 был разрешён по stale probability surface
и экстремально дешёвой цене, хотя рынок уже сообщал о вероятном source lag.

Текущий executable mark YES35 — `NO_EVIDENCE` из-за отсутствия bid; официальный
settlement также не закрыт. Поэтому это неблагоприятная открытая paper-позиция,
но ещё не официальный реализованный loss.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-4b115f28-cc75-409a-aff4-7e79b7d372fe.png`, SHA256 `d50d8e16…` | В `11:14Z` UI показывает 36°C 99.9%, остальные видимые корзины ниже1% | Observed / high для UI; не settlement и не fill |
| Atomic archives `00:21–08:20Z` | Точные книги36, P36, operational max и receipt clocks | Corroborated / high |
| WU intraday settlement evidence | 36°C наблюдались `05:00Z`, first-seen системой `07:45:07Z` | Corroborated / high |
| Reprice strategy lab generation `fc5d7354…` | Paper entry YES35 по0.2¢ в06:25:44Z | Corroborated / high |
| Reprice selector v2 latest | `PERSISTENT_VALUE_TOP2` 35°C имеет reasons=[] и пропущен как admissible | Corroborated / high |
| Architecture repair observer v3 | Тот же station-day теперь BROKEN/NO_EVIDENCE, monetary_permission=false по stale settlement conflict | Corroborated / high |
| Official weather closeout | Для ZGSZ 13 Aug официальный паспорт отсутствует | Corroborated / high |

Файловое время скрина — `2026-08-13T11:14:46Z`, или `19:14:46`
`Asia/Shanghai`. Часовой пояс графика и точные cursor-times неизвестны.

## Причинная временная линия

Контракт: Shenzhen, market station `ZGSZ`, settlement observation `45035 / Lau
Fau Shan`, Celsius, nearest-integer buckets.

| UTC / Shenzhen | Что было известно тогда | YES36 | Действие системы | Вывод |
|---|---|---:|---|---|
| 00:21 / 08:21 | operational max31; P36=7.64% | bid/ask `6/9¢`, avg9¢, 11.11 shares | нет entry36 | Исполнимо, но отрицательно уже до fee |
| 01:50 / 09:50 | operational max32; P36=9.42% | bid/ask `7/9¢`, avg9.5238¢, 10.5 shares | нет entry36 | Почти равные числа, но after-cost edge отрицателен |
| 03:01 / 11:01 | operational max32; P36=10.13% | bid/ask `8/11¢`, avg11.111¢, 9 shares | нет entry36 | Правильный no-trade |
| 03:00 physical / 05:40 first-seen | Settlement station фактически достигает35; receipt приходит с задержкой2ч40м | рынок начинает пересматривать35/36 | strict authority остаётся NO_EVIDENCE | Source lag уже существенен |
| 04:20 / 12:20 | operational max33; P36=12.94% | bid/ask `29/36¢`, `$1`=2.78 shares < min5 | нет entry36 | Уже дорого и не проходит minimum |
| 05:00 physical / 07:45 first-seen | Settlement station фактически достигает36 | рынок получает полезную информацию раньше системы | receipt36 ещё отсутствует | Timing edge потерян |
| 05:31 / 13:31 | operational max33; settlement feed видит лишь33; P36=12.94% | bid/ask `29/44¢`, 2.27 shares < min5 | нет entry36 | Правильный поздний отказ |
| 06:25 / 14:25 | operational max33; stale settlement receipt содержит max35, status NO_EVIDENCE | YES36 `90/94¢`; YES35 `0.1/0.2¢` | TOP2 открывает YES35, 500 shares | Legacy writer обходит source-authority safety |
| 06:56 / 14:56 | receipt36 всё ещё не получен | YES36 `99/99.8¢` | value-входа больше нет | Рынок уже завершил reprice |
| 07:45 / 15:45 | first-seen settlement max36, observed05:00 | YES36 около99.9¢ | authority приходит слишком поздно | Алгоритмически честный entry невозможен |
| 11:14 / 19:14 | UI36 99.9% | screenshot only | — | Наблюдаемый итог, official pending |

## Бounded counterfactuals

### Фактическое решение

- Нет YES36.
- Есть YES35 `PERSISTENT_VALUE_TOP2`: avg0.2¢, 500 shares, total cost `$1.0499`.
- Текущий mark `NO_EVIDENCE`; направление резко неблагоприятное.

### Самый ранний исполнимый YES36

В 00:21Z ask9¢ и 11.11 shares были реальны, но P36=7.64%. В 01:50Z
avg9.5238¢ против P36=9.418%. Ни один момент не имел положительного expected
edge после комиссии. Купить победителя лишь потому, что теперь известен исход,
— hindsight, а не воспроизводимая стратегия.

### Улучшенный дисциплинированный baseline

Правильное решение — **не покупать36** при отрицательном edge и одновременно
**не покупать35**, когда:

1. settlement receipt stale/NO_EVIDENCE;
2. рынок уже держит соседнюю36 около94%;
3. цена35 упала к0.2%, что является сигналом вероятной новой информации, а не
   автоматически огромного value;
4. operational station и settlement station имеют расходящиеся high-water.

## Почему архитектура ошиблась на 35°C

1. Probability surface оставила P35=26.81% и P36=12.94%, потому что conditioning
   floor был operational max33.
2. Settlement evidence уже содержал max35, но был stale и `new_money=false`.
3. `PERSISTENT_VALUE_TOP2` использовал вероятность и цену, но не требовал GREEN
   source authority перед созданием paper exposure.
4. Цена0.2¢ превратила stale P35 в фантастический expected PnL `+$133.01`, хотя
   рынок уже оценивал противоположный исход36 в94%.
5. Новый architecture observer v3 правильно возвращает `BROKEN/NO_EVIDENCE`
   и `monetary_permission=false`, но эта защита ещё не закрывает legacy lab writer.

## Три преимущества

| Edge | Оценка | Причина |
|---|---|---|
| Weather | **no для36; stale false edge для35** | P36 не превосходила executable cost; P35 опиралась на отставший conditioning floor |
| Timing | **no** | рынок переоценился до first-seen receipt36 |
| Execution | **yes early для36, но без edge; yes для35, но плохое решение** | ранний36 проходил min5; поздний35 дал500 shares |

## Альтернативные объяснения

1. **Рынок получил Lau Fau Shan 36°C раньше Polymeteo — наиболее вероятно.**
   Physical observation05:00, market36 уже94% в06:25, system first-seen07:45.
2. **Тонкий стакан/одна сделка — ослаблено.** Reprice сохранялся: 94%→99.8% и
   затем99.9% на скрине, с сотнями долларов depth.
3. **Неверная station substitution — не подтверждено.** Контракт 45035/Lau Fau
   Shan совпадает с registry предыдущих дней; проблема в delivery latency и
   смешении operational ZGSZ с settlement history, не в неизвестной подмене.
4. **UI stale — маловероятно.** Независимые atomic books подтверждают движение.

## Связь с предыдущими случаями

- **Шэньчжэнь 11 Aug:** causal max36 + heating позволили купить будущий37 по14¢;
  это положительный overshoot control.
- **Шэньчжэнь 12 Aug:** TOP2 правильно купил будущий36 по13¢, но отдельно открыл
  проигрывающий35. На двух подряд рассмотренных днях с winner36 (`12–13 Aug`)
  в `2/2` присутствует ошибочный YES35; только в `1/2` был хороший YES36.
- **Буэнос-Айрес 12 Aug:** рынок уже знал12°C, а lagging source/model купили NO12.
  Шэньчжэнь13 повторяет механизм `extreme market disagreement + stale source`.
- **Гуанчжоу 13 Aug:** ранний run consensus35 был успешен, но последующий NO35
  конфликтовал. Вместе кейсы показывают, что дешёвая цена полезна только при
  свежей authority и coherent portfolio state.

Learning fingerprint:

- `case_id`: `shenzhen-2026-08-13-missed-36c-stale-source-35c-trap`
- `station_icao`: `ZGSZ`
- `market_date`: `2026-08-13`
- `failure_layer`: source timing / legacy strategy admission
- `failure_mode`: winner had no positive early edge; stale probability admitted impossible adjacent bucket
- `opportunity_status`: winner seen and correctly filtered early / adverse adjacent captured
- `repair_hypothesis`: `SOURCE_AUTHORITY_GATE_FOR_ALL_PAPER_WRITERS`
- `repair_test_status`: `v3_supported_legacy_writer_not_closed`

## Следующий честный тест

1. Не продвигать YES36 как missed profit: ранний edge не доказан.
2. В shadow пропустить каждую legacy entry family через один source-authority
   admission contract; stale/BROKEN settlement conflict должен давать
   `BLOCKED_SOURCE_AUTHORITY`, даже при огромном apparent expected PnL.
3. Добавить market-lead quarantine: при соседней корзине ≥90% сначала срочно
   обновить exact settlement source, не торговать противоположную дешёвую корзину.
4. Replay Aug12–13: хороший36 Aug12 должен остаться разрешённым, плохие35 обоих
   дней — блокироваться без изменения probability formula.
5. После official closeout обновить исход и paper PnL; threshold не менять по
   одному кейсу.

## Статус

`CONTRADICTED missed-positive-edge YES36 / PROVEN stale-source YES35 admission defect / official pending`.
