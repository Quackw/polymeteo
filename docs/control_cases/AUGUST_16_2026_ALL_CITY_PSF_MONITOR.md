# Все температурные рынки Polymarket за 16 августа 2026 — PSF monitor

## Итог простыми словами

На срезе `2026-08-16 11:06–11:21 UTC` просмотрен полный публичный roster из **51** рынка максимальной температуры. **23** рынка уже имели лидера `>=95%`; это рыночный статус, а не official settlement.

Главный результат дня: будущая текущая лидер-корзина девять раз торговалась по графической CLOB history не дороже 10¢, но Polymeteo сохранил причинный `$1` paper receipt не дороже 10¢ только для **одного** такого победителя — Chengdu 30°C. Ещё пять точных корзин широкий jump-observer увидел позднее/дороже: Seoul 12¢, Beijing 16¢, Kuala Lumpur 11¢, Guangzhou 16¢, Manila 18¢. Tokyo, Shanghai в дешёвой фазе, Shenzhen и ещё часть рынков были пропущены.

Cycle 6 создал три возможности за день: Helsinki →20°C (filled, достигнута, позже invalidated, TP не реализован), Tel Aviv →31°C (NO_ENTRY), Shenzhen →32°C (filled, не достигнута, invalidated). Ни одна из трёх target-корзин сейчас не является лидером своего рынка. Это не official PnL и не доказательство окончательной убыточности transition/TP идеи, но это прямое доказательство, что deterministic `ровно +1 градус` не решает выбор корзины при многоградусном/дискретном переходе станции.

## Что было проверено

- После первичного API sweep выполнен отдельный буквальный browser-pass: открыты **все 51 event page**, на каждой принудительно выбран график `Макс`; 51/51 страниц загрузили full chart и event identity без ошибки.
- Для 47 WU-рынков station code прочитан непосредственно из правил страницы. Четыре особых источника также проверены отдельно: Hong Kong — `weather.gov.hk`; Istanbul `LTFM`, Moscow `UUWW` и Tel Aviv `LLBG` — NOAA WRH timeseries.
- Текущие outcome prices и contracts дополнительно сверены с публичным Gamma API, а траектории всех цветных YES-линий — с CLOB history каждого outcome-токена.
- Public CLOB price history по всем outcome-токенам 23 почти закрытых событий с local-day cutoff.
- Актуальный server68: Cycle 6 state, broad station-jump receipts, legacy operator paper positions и architecture shadow generation.
- Live trading, orders, risk и Telegram не включались; модельные формулы не менялись.
- Захват PNG из in-app browser в этой сессии завершился timeout, поэтому скрин не выдан за доказательство. Это не помешало открыть и проверить 51/51 full-chart pages; DOM, per-token line history и серверные causal receipts указаны отдельно.

## 23 рынка с лидером не ниже 95%

`day min` — минимум текущего лидера в публичной CLOB chart history после местной полуночи. Это доказывает отображённую цену, но не `$1` исполнение. `jump paper` — сохранённый Polymeteo `$1` receipt точного YES-токена с minimum-order/depth проверкой.

| Город | Текущий лидер | Сейчас | day min | Решающий переход от | Точный jump paper | Cycle 6 | Вердикт |
|---|---:|---:|---:|---:|---:|---|---|
| Seoul | 27°C | 99.75% | 9.0¢ | 26°C | 12¢ | — | Точную корзину увидели, но не в показанной 9¢ фазе и не строгим Cycle 6. |
| Wellington | 10°C | 99.95% | 81.0¢ | 11°C | — | — | Переворот был, дешёвого winner-входа не было. |
| Lucknow | 31°C | 98.7% | 21.5¢ | 30°C | — | — | Не low-entry; строгого exact receipt нет. |
| Tel Aviv | 33°C | 99.0% | 57.5¢ | 32°C | — | target31 NO_ENTRY | Cycle 6 выбрал +1, но текущий лидер оказался +3 от max30. |
| Tokyo | 26°C | 99.8% | 0.7¢ | 27°C | — | — | Крупный пропуск дешёвой точной корзины; station-jump exact winner отсутствует. |
| Hong Kong | 33°C | 99.85% | 37.0¢ | 32°C | — | — | Переворот без дешёвого winner-входа. |
| Shanghai | 29°C | 99.9% | 3.0¢ | 28°C | — | — | Дешёвая фаза winner пропущена; позднее наблюдение не равно раннему fill. |
| Singapore | 32°C | 99.95% | 44.5¢ | 33°C | — | — | Не low-entry; exact strict position нет. |
| Taipei | 36°C | 99.95% | 18.5¢ | 35°C | — | — | Соседние whipsaw-переходы, точная strict position отсутствует. |
| Chongqing | 37°C | 99.95% | 33.5¢ | 38°C | — | — | Финальный откат с upper basket; дешёвого winner proof нет. |
| Beijing | 28°C | 99.95% | 9.5¢ | 27°C | 16¢ | — | Направление увидели позднее low; 9.5¢ window не захвачен receipt. |
| Wuhan | 32°C | 99.95% | 21.5¢ | 31°C | — | — | Не low10; strict exact отсутствует. |
| Chengdu | 30°C | 99.8% | 2.5¢ | 31°C | 7¢; legacy exact 5¢ | — | Единственный доказанный точный winner <=10¢; линии overlap и не складываются. |
| Shenzhen | 35°C | 99.55% | 5.0¢ | 34°C | — | target32 filled | Сильный промах корзины: target +1 не достигнут, лидер +4 от max31; source later BROKEN. |
| Istanbul | 26°C | 96.0% | 24.0¢ | 25°C | — | — | Почти закрыт, но ещё не final; no low10 proof. |
| Busan | 26°C | 99.5% | 27.0¢ | 27°C | —; legacy exact 35¢ | — | Exact winner был взят старой линией, но не дешёво. |
| Kuala Lumpur | 33°C | 99.95% | 6.5¢ | 32°C | 11¢ | — | Winner увидели после дешёвой фазы. |
| Guangzhou | 37°C | 99.95% | 6.5¢ | 36°C | 16¢ | — | Winner увидели, но 6.5¢ window не захвачен. |
| Qingdao | 33°C | 99.95% | 34.5¢ | 35°C | — | — | Upper basket был ложным лидером; exact strict отсутствует. |
| Karachi | 32°C | 99.5% | 58.0¢ | 33°C | — | — | Не low-entry; поздний возврат вниз. |
| Manila | 32°C | 99.95% | 7.5¢ | 31°C | 18¢ | — | Winner увидели позднее; low window пропущен. |
| Jinan | >=26°C | 99.95% | 77.0¢ | 25°C | — | — | В текущем architecture roster отсутствует; coverage gap. |
| Zhengzhou | >=32°C | 99.95% | 44.5¢ | 31°C | — | — | В текущем architecture roster отсутствует; coverage gap. |

### Сводка по этим 23

- У всех 23 public history показывает хотя бы одну смену лидера перед текущим состоянием. Точные количества мелких пересечений не считаются торговыми переворотами: несинхронные chart samples дают дребезг и не доказывают fill.
- 9/23 текущих лидеров показывались по `<=10¢` в local day.
- Broad jump observer создал exact-winner `$1` paper receipt в 6/23 городах при любой цене, но лишь в 1/9 дешёвых случаев по `<=10¢`.
- Legacy operator имел exact YES в двух городах: Chengdu и Busan. Это отдельная overlapping линия, не Cycle 6 PnL.
- Cycle 6 покрыл только два из этих 23 закрывающихся рынков (Tel Aviv, Shenzhen); третья возможность — ещё не закрытый Helsinki. Точных текущих лидеров среди трёх targets: 0.
- Architecture generation содержал 21/23 закрывающихся событий, но Jinan и Zhengzhou отсутствовали. На позднем snapshot clean settlement-authorized max был только у HKO и LTFM; это не доказывает отсутствие authority в более раннее окно, но доказывает слабую late-day continuity.

## Остальные 28 рынков — ещё не считаем закрытыми

| Город | Текущий лидер | Вероятность | Что делаем |
|---|---:|---:|---|
| Amsterdam | 23°C | 82.5% | monitor |
| Ankara | 27°C | 76.5% | monitor |
| Atlanta | 96–97°F | 67.5% | monitor |
| Austin | 100–101°F | 48.5% | open |
| Buenos Aires | 18°C | 56.0% | open |
| Cape Town | 17°C | 49.0% | open |
| Chicago | 86–87°F | 64.5% | monitor |
| Dallas | 102–103°F | 63.5% | monitor |
| Denver | 82–83°F | 41.0% | open |
| Helsinki | 21°C | 69.0% | Cycle 6 target20 не лидер; monitor |
| Houston | 96–97°F | 68.0% | monitor |
| Jeddah | 38°C | 64.5% | wide spread; NO_EVIDENCE execution |
| London | 26°C | 59.5% | open |
| Los Angeles | 76–77°F | 60.5% | monitor |
| Madrid | 34°C | 82.0% | monitor |
| Mexico City | 26°C | 56.5% | open |
| Miami | 92–93°F | 67.5% | monitor |
| Milan | 35°C | 61.5% | monitor |
| Moscow | 24°C | 88.5% | near-close, но ниже порога |
| Munich | 31°C | 58.0% | open |
| NYC | 80–81°F | 44.5% | open |
| Panama | 30°C | 42.0% | 31°C рядом 34%; MPMG control |
| Paris | 31°C | 72.5% | monitor |
| San Francisco | 70–71°F | 49.5% | open |
| São Paulo | 28°C | 28.0% | 26°C рядом 25.5%; open |
| Seattle | 74–75°F | 50.0% | open |
| Toronto | 26°C | 40.5% | open |
| Warsaw | 30°C | 64.5% | 31°C 33.5%; monitor |

## Что повторилось, а что новое

### Повторилось — PROVEN/PARTIAL

1. **Wrong-neighbour basket selection.** Система видит продолжающийся нагрев, но выбирает соседнюю корзину вместо той, куда реально перераспределяется рынок. Это уже было на 13–15 августа и повторилось в Cycle 6.
2. **Observer/action gap.** Широкий observer иногда видит точный winner, но strict frozen линия не превращает его в отдельную каноническую paper position.
3. **Cheap chart price != executable trade.** Девять low10 графиков — только PARTIAL; causally executable `$1` proof <=10¢ есть лишь у Chengdu.
4. **Authority continuity/coverage.** Поздний clean authority редок, а два новых рынка вообще отсутствуют в architecture roster. Settlement-защиту нельзя ослаблять; нужно чинить coverage и receipt continuity.

### Новое существенное наблюдение — PARTIAL

**Discrete station step-skip.** Текущий Cycle 6 предполагает точный переход `max → max+1`. Но официальный/settlement-подобный источник обновляется дискретно и может следующим receipt показать сразу `+2/+3/+4`. Тогда физическая температура непрерывно прошла +1, но рынок мог не дать корзине +1 торгового лидерства или TP до следующего print. Tel Aviv target31 при текущем лидере33 и Shenzhen target32 при лидере35 — два прямых примера. Это ещё не готовая прибыльная формула, но уже отдельная архитектурная причина неверной корзины.

## Что делать дальше

1. Cycle 6 оставить frozen; не переписывать сегодняшние три opportunities.
2. Добавить отдельный shadow-only диагностический контур `SETTLEMENT_STEP_SKIP_BASKET` с новой activation boundary: оценивать распределение следующего **наблюдаемого station print** по +1/+2/+3, а не считать +1 гарантированной корзиной.
3. Сначала закрыть безопасный coverage repair Jinan/Zhengzhou и доказать station/date/unit/bucket/source mapping.
4. Отдельно проверить historical receipt cadence и размер station jumps для минимум 20 независимых переходов; market/limit execution и TP25/50/90 считать альтернативами.
5. До official settlement не называть текущих 95–100% лидеров официальными победителями и не считать open marks прибылью.

## Evidence grades

- **PROVEN:** текущий roster 51; 23 market leaders >=95%; Cycle 6 state содержит 3 opportunities; exact `$1` paper receipts и их цены; architecture coverage 21/23; safety paper/shadow-only.
- **PARTIAL:** девять chart-history low10 и решающие смены лидера — causal market history, но без полной `$1` book глубины в каждом low point; step-skip как повторяемая причина подтверждён двумя Cycle 6 кейсами, но ещё не независимой когортой.
- **NO_EVIDENCE:** official settlement и официальный дневной PnL за 16 августа; исполнимость всех визуальных low; прибыльность нового step-skip selector.
