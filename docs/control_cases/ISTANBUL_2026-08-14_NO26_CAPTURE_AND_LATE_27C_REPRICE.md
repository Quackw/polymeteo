# Стамбул / LTFM — 2026-08-14, ранний NO26 пойман, поздний YES27 уже дорог

## Проверяемое утверждение

**Утверждение:** Polymeteo заранее и исполнимо поймал движение рынка от 26°C
к 27°C и мог купить сам `YES 27°C` до его роста к 98–99%.

**Вердикт: PARTIAL.** Ранний forecast-value trade `NO 26°C` действительно был
открыт по 35¢ с сохранённым стаканом и закрыт по 55¢ до позднего движения:
реализованный paper PnL `+$0.503571` на total cost `$1.0325`. Позже этот token
дошёл до bid 99.9¢. Однако отдельный дешёвый post-proof вход в `YES 27°C` не
доказан и фактически отсутствует: при первой сохранённой late evaluation
27°C уже имел bid/ask `98/99¢`, `$1` давал только 1.01 shares при minimum 5,
а after-cost edge был отрицательным.

Официальный исход на момент скринов ещё **pending**. Скрины показывают
рыночное доминирование 27°C, а не settlement.

## Доказательства

| Источник | Что подтверждает | Grade |
|---|---|---|
| Скрины Polymarket | 26°C долго 40–65%, затем около0%; 27°C поздно вырос к98%; 28°C 2.8% | displayed / medium |
| `weather_causal_candidates_2026-08-14.json` | Actual paper `NO26`: entry, fee, shares, TP25-depth exit и PnL | corroborated / high |
| Reprice lab state | Нет позиции YES27; late PEAK_TRANSITION оставлен observation-only | corroborated / high |
| LTFM retained high-water evidence | Max27, current26, observation clock, ветер и облачность | corroborated / high |
| Gamma/event contract | LTFM/NOAA identity, exact Celsius buckets, event ещё active/not closed | corroborated / high |

Артефакты скринов:

- capture `2026-08-14T12:30:21Z`, SHA256
  `b0e16d5ddc70d3047e191f09d78c08a2316c7ab905cecac0e890fb11d4405857`;
- capture `2026-08-14T12:30:57Z`, SHA256
  `73dc035cff4712afc1267d40f664b895b0dc31a730cdb1ebc3bee59f254b7291`.

Ось времени графика Polymarket неизвестна: без cursor timestamp по ней нельзя
восстановить точную секунду вертикального движения.

## Временная реконструкция

Время сначала UTC, затем `Europe/Istanbul` (`UTC+3`). Settlement contract:
максимальное значение `Temp` в NOAA WRH timeseries для `LTFM`, whole Celsius.

| Время | Причинно доступная погода | Рынок / решение |
|---|---|---|
| 13 Aug 23:50 / 14 Aug 02:50 | LTFM current/max23; модели mean25.235°C, exact P26≈31.61% | `NO26` куплен по35¢: 2.857 shares, fee3.25¢, total `$1.0325` |
| 08:15 / 11:15 | День ещё прогревался; будущий max27 неизвестен | TP25-depth exit `NO26` по55¢, realized `+$0.503571` |
| 08:55 / 11:55 | В сохранённом blocked journal max ещё26 | Cheap `YES28` около4.69¢ заблокирован моделями/физикой; later bid max10.6¢, settlement thesis ухудшилась |
| observation 11:20 / 14:20; retained high-water receipt later | LTFM уже имеет max27 | Receiver27 становится физически допустимым, но дешёвая книга не сохранена |
| context 12:01 / 15:01 | max27, cooling started, after expected peak; P27≈84.97%, P28≈14.92% | 27 уже отображается bid/ask98/99¢ |
| quote 12:25 / 15:25 | max27, current26; позже подтверждены BKN и NE wind24kt | `YES27` observation-only: ask99¢, $1=1.0101 shares < min5, expected after-cost PnL `-$0.1422` |
| 12:30 / 15:30 | тот же день ещё не finalized | Скрины: 27≈98%, 28=2.8%, 26≈0% |

В latest weather receipt high-water observation указан `08:50Z`, а semantic
market-confirmed observation — `12:06` local. Это показывает source/receipt
различие; использовать раннее observation time как будто система уже знала его
нельзя.

## Decision audit

### Что сработало

- Forecast/value слой правильно поставил против точного 26°C до движения.
- Вход и выход исполнимы на сохранённой глубине; это не чтение линии графика.
- TP25 зафиксировал реальную бумажную прибыль, не выбирая максимум задним числом.
- Upper-tail `YES28` не был куплен только потому, что стоил дёшево.
- Late `YES27` не был куплен по99¢ при отрицательном after-cost edge и
  нарушении `$1/min5`.

### Что не сработало

- Система не поймала сам `YES27` в дешёвом окне, если такое исполнимое окно
  существовало после causal receipt. Первая сохранённая receiver evaluation уже
  слишком поздняя.
- NO26 был закрыт до физического 27°C. TP25 дал `+$0.503571`, тогда как поздний
  executable mark token достиг `+$1.821643`. Разница — упущенный upside, но
  максимум нельзя назначать новой политикой по одному кейсу.
- Та же causal research lane одновременно открыла `YES25` по31¢. На последней
  сохранённой оценке он оставался открыт с mark `-$0.132226`; при официальном
  27°C он проиграет. Поэтому `+$0.503571` — успех отдельного NO26 trade, а не
  доказанная прибыль всего station-day портфеля.
- В blocked journal для LTFM появляются `wu_missing` причины, хотя рынок
  разрешается NOAA. Они не были единственным blocker, но загрязняют объяснение.
- Reprice lab держит пять policy-копий раннего проигрышного `YES24` из одного
  entry group. Это одна exposure, не пять независимых сделок.

## Альтернативные объяснения

1. **Рынок отреагировал на LTFM max27.** Наиболее вероятно: 26 физически
   обнулился, 27 стал лидером после station high-water.
2. **Вертикаль — last-trade/thin-book шум.** Частично возможно; поэтому
   используются exact books, а не только UI line.
3. **Рынок увидел station data раньше Polymeteo.** Возможно и согласуется с тем,
   что первая сохранённая receiver quote уже 99¢. Publication clock не
   восстановлен полностью.
4. **27°C уже официальный winner.** Не доказано: день и official finalization
   ещё не завершены на capture.

## Три преимущества

| Возможность | Weather edge | Timing edge | Execution edge |
|---|---|---|---|
| Early `NO26` | yes, forecast-value | yes | yes; captured and exited |
| Post-proof `YES27` | yes after max27 | no, first retained evaluation late | no at `$1/min5` |
| Cheap `YES28` | weak/negative | transient reprice only | entry possible, thesis correctly blocked |

## Ограниченные контрфакты

- Actual `NO26` TP25: `+$0.503571`; это единственный realized result.
- Hold `NO26` до последнего proven bid99.9¢ дал бы около `+$1.821643`, но это
  hindsight upper bound, не разрешённый выбор выхода.
- Покупка `YES27` по99¢ не проходит fixed `$1/min5` и имела отрицательный
  expected after-cost PnL. При `$10` minimum прошёл бы, но edge оставался
  отрицательным; увеличение капитала не создаёт преимущество.
- Cheap `YES28` кратко давал paper reprice, но поздняя physical state и current
  market 2.8% поддерживают блокировку, пока official outcome pending.

## Связь с предыдущими LTFM-кейсами

Недавняя тройка Aug11/Aug13/Aug14 показывает разные способы торговать один и
тот же reached bucket 27:

- Aug11: post-proof YES27 пришёл уже при96¢ — receiver missed;
- Aug13: YES27 пойман по19¢ после authorized max27 — receiver captured;
- Aug14: ранний NO26 пойман по35¢ и закрыт по55¢, но late YES27 снова пришёл
  только при99¢ — forecast-value captured, receiver missed.

Значит правило не «всегда покупать 27» и не «всегда fade верх». Полезный
контракт состоит из source identity, receipt time, exact book, min-order и
предзаданной exit policy. В трёх последних comparable LTFM days сам дешёвый
post-proof receiver27 доказан только `1/3`; ранние forecast/value позиции —
другой механизм и должны считаться отдельно.

## Learning fingerprint и следующий тест

- `case_id`: `istanbul-2026-08-14-no26-capture-late-27c-reprice`
- `weather_regime`: reached27 / cooling / NE wind / one-degree overshoot risk
- `information_trigger`: retained LTFM high-water 26→27
- `market_behavior`: long 26 leadership, sharp 26→27 repricing
- `opportunity_status`: early NO26 captured; cheap post-proof YES27 unproven
- `failure_layer`: receiver source-to-book timing and source-specific reporting
- `repair_hypothesis`: event-driven LTFM max-advance snapshot plus NOAA-specific
  blocker vocabulary; preserve all execution and physical guards
- `repair_test_status`: forward_shadow_pending

Следующий честный тест — на пяти новых LTFM station-days сохранять exact
generation при каждом high-water advance, ближайшие книги `T/T+1`, publication
и receipt clocks. Успех: receiver evaluation не позже пяти минут после receipt;
провал: рынок уже >90% во всех пяти случаях или дешёвый post-proof receiver
систематически отсутствует. Production/live правила по одному кейсу не менять.

## Статус

`early NO26 paper capture PROVEN / cheap post-proof YES27 CONTRADICTED by retained
evaluation / official winner pending / forward shadow only`.
