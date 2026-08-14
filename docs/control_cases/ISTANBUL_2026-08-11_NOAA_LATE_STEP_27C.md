# Стамбул / LTFM — 2026-08-11, поздний NOAA step 26→27°C

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить `YES 27°C` по
низкой цене после того, как resolving-station LTFM уже напечатала 27°C, но до
переоценки рынка.

**Вердикт: CONTRADICTED.** До официального station print 27°C рынок давал
цены порядка 47–80¢, но это была прогнозная ставка с отрицательным модельным
edge и $1 не проходил minimum size. Когда причинный LTFM print 27°C попал в
Polymeteo, книга уже была bid `95¢` / ask `96¢`, и $1 давал только 1.04 акции
при минимуме 5. Дешёвого post-proof входа в 27°C не было.

При этом отдельный ранний paper trade `YES 26°C` был взят по средней цене
`0.7165¢`: TP25 реализовал `+$0.36339`, а HOLD временно имел большой
исполняемый mark. После нового max 27°C exact bucket 26°C физически стал
проигрышным, но HOLD state сохранил старый положительный mark. Это отдельный
lifecycle/reporting gap.

Статус: `27°C alerted too late for execution / 26°C early option captured /`
`paper-shadow only`. Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-63da8630-2b82-45bd-9a3d-ca39cb2d1e3f.png` | В 13:22Z UI показывает 27°C 88%, 28°C 9%, 29/26 ниже 1%; до этого линии 26/27/28 многократно пересекались | Observed / high; chart не доказывает fill |
| Server68 v12 decision journal | NOAA/LTFM observations, source-arrival time и точные книги | Corroborated / high |
| `weather_reprice_strategy_lab_v1/state.json` | Ранний 26°C entry, TP25 close, HOLD marks и отсутствие 27°C position | Corroborated / high |
| Jump/lifecycle journals | Отдельного WU jump observation для LTFM нет | Corroborated / high |
| Official closeout passport | NOAA WRH/LTFM, `source_finalized=false`, closeout ещё не due | Corroborated / high |

Скрин сделан `2026-08-11T13:22:22Z` (`16:22` в Стамбуле). Часовой пояс
оси Polymarket неизвестен. UI percentages — последний отображаемый рынок, а
не гарантированная двусторонняя цена.

## Что означают четыре линии

- `28°C` (тёмно-синяя) был ранним фаворитом около 55–60%: рынок ожидал ещё
  несколько градусов прогрева.
- `27°C` (голубая) начал около 35%, затем боролся с 28°C и стал фаворитом,
  когда дневной максимум приблизился к этой границе.
- `26°C` (оранжевая) был дешёвой ранней опционностью, позднее вырос до
  десятков процентов, когда LTFM держал max 26°C, и обнулился после print 27°C.
- `29°C` оставался дешёвым верхним tail и к скрину почти исчез.

Поэтому график выглядит хаотично, но физически последователен: прогноз
изначально центрировался на 27–28, фактический максимум прошёл 24→25→26→27,
и рынок несколько раз пытался преждевременно назвать финальный bucket.

## Информационно-временная цепочка

Станция `LTFM`, timezone `Europe/Istanbul` (UTC+3), market unit `C`, rule
`nearest_integer`, settlement source `NOAA WRH timeseries Temp / LTFM`.

| UTC / Стамбул | Что было причинно известно | Книга / модель | Решение |
|---|---|---|---|
| 10 Aug 19:26 / 22:26 | Новый день ещё до основного прогрева; model P(26)=5.83% | `YES 26` avg $1 `0.7165¢`, 139.567 shares | Lab открыл HOLD и TP25 |
| 11 Aug 07:11 / 10:11 | Max ещё 24°C | 26°C exit avg `1.0651¢` | TP25 закрылся `+$0.36339` |
| 07:50 / 10:50 | LTFM max становится 25°C | 26 ask 7.7¢; 27 ask 87¢ | 27 дорог и не проходит min-order |
| 10:20 / 13:20 | LTFM печатает max 26°C | 26 bid/ask 16/17.4¢; 27 77/80¢; 28 5/6¢ | Модель выбирает дешёвый 28°C; 26 receiver имеет отрицательный calibrated EV |
| 11:40–12:45 / 14:40–15:45 | Max всё ещё 26°C; BKN, N/NE wind 14–15kt | 26 колеблется 21–55¢; 27 40–80¢; 28 3–7¢ | Нельзя знать будущий print 27; дешёвого доказанного 27 entry нет |
| 12:50 / 15:50 | **LTFM observation печатает 27°C**, wind 040°/16kt, SCT | — | Новый физический максимум создан |
| **13:15:37 / 16:15:37** | Polymeteo впервые связывает print 27 с той же generation/book | **27 bid 95¢ / ask 96¢; $1=1.04 shares < min5** | `OBSERVATION_ONLY`: причинный сигнал уже неисполняем для $1 |
| 13:20:37 / 16:20:37 | Max 27°C удерживается | 27 bid 80¢ / ask 96¢; 28 bid5¢/ask14¢ | UI всё ещё колеблется, но spread огромен |
| 13:22 / 16:22 | Время скрина | UI: 27=88%, 28=9%, 26/29<1% | Это не settlement |
| после скрина, 13:50 / 16:50 | current падает до26, max остаётся27 | 27 около96/99¢ | Official source всё ещё не finalized |

Событие наблюдалось LTFM в `12:50Z`, а atomic chain впервые использовала его
около `13:15Z`: примерно 25 минут source-arrival lag. Однако даже первая
совмещённая книга уже стоила 96¢. Не доказано, что более частый наш poll дал
бы дешёвый fill: неизвестно, когда NOAA endpoint фактически опубликовал строку,
а рынок мог получить её одновременно или раньше.

## Что реально взяла система

### Ранний `YES 26°C`

- entry avg: `0.00716502`;
- shares: `139.567` на $1;
- fee: `$0.04964`, total cost `$1.04964`;
- TP25 close: `+$0.36339`;
- maximum proven executable mark в state: `+$33.40268`;
- последний proven mark перед обвалом: `+$12.926145` в 12:51Z.

Максимальный mark и последний mark не являются realized PnL. После station
print 27°C корзина 26°C не может выиграть exact-degree settlement. Скрин уже
показывает 26°C ниже 1%, а HOLD state продолжает хранить последний положительный
proven quote. Значит операторский слой обязан показывать `weather_invalidated /
current_mark_NO_EVIDENCE`, а не старые `+$12.93` как текущую прибыль.

### `YES 27°C`

Не открыт. До print 27°C это была дорогая гипотеза, после print — уже 96–99¢ и
ниже min-order для $1. Классификация: `alerted too late / correctly not filled`.

### `YES 28°C`

Модель repeatedly выбирала 28°C по 5–7¢ с P≈47.46%, а после max27 давала
P≈54.49%. Lab не открыл новую позицию из-за `one_entry_per_lane_station_date`.
Официальный исход pending, поэтому это пока не доказанный пропуск и не
доказанная ошибка. Высокая P(28) после late 27 print, при falling current и
NE wind, является calibration question для будущего closeout.

## Альтернативные объяснения

1. **Рынок реагировал именно на NOAA 27°C.** Наиболее вероятно: вертикальный
   переход совпадает с новым station max, а 26°C обнуляется физически верно.
2. **Это thin-book/last-trade шум.** Частично подтверждается: скрин показывает
   27=88%, тогда как same-window book имел 80/96¢. UI line нельзя считать fill.
3. **Forecast/model run сдвинул рынок раньше источника.** Возможно для ранних
   пересечений 27/28; точного внешнего publication clock нет.
4. **Source mismatch.** Маловероятно: market и operational chain используют
   LTFM/NOAA и exact date/unit. WU intraday отсутствовал, но settling station
   identity совпадает.
5. **27°C уже официальный победитель.** Не доказано: closeout `NO_EVIDENCE`,
   source finalization ещё не due.

## Три преимущества

| Кандидат | Weather edge | Timing edge | Execution edge |
|---|---|---|---|
| Early YES26 | yes, forecast-only | yes | yes; captured |
| Post-proof YES27 | yes after 12:50 print | no; chain saw it after reprice | no at $1/min5 |
| YES28 | model-only, unproven | directionally visible | yes at 5–14¢, outcome pending |

## Ограниченные контрфакты

- Actual TP25 26°C: `+$0.36339` — честный realized paper result.
- HOLD 26°C: было доказанное окно закрыть дороже, включая max mark
  `+$33.40`, но выбор этого максимума задним числом запрещён. После print27
  disciplined current mark должен стать near-zero/NO_EVIDENCE.
- Покупка 27°C по 47¢ в 12:45Z использовала бы будущий print: в тот момент
  source max был только26, model P27≈34.99%, expected PnL отрицательный и $1
  не проходил min-order. Такой counterfactual отклонён.
- Покупка 28°C по 5–7¢ была исполнима, но не может оцениваться до official
  closeout.

$10 нельзя выводить линейно: для 26°C state уже показывал ограниченную bid
depth, а последний $10 exit был `NO_EVIDENCE`.

## Связь с предыдущими LTFM-кейсами

В явном reviewed LTFM cohort теперь `4 cases`:

- May5: upper 16°C не напечатан, победил15;
- May7: live/proxy underread, final NOAA оказался на градус выше;
- May13: 24°C false upper не напечатан, победил23;
- Aug11: late 27°C **напечатан**, уничтожив anchor26.

Итого `2/4` — failed upper, `2/4` — поздний/недочитанный one-degree print.
Малая серия прямо запрещает правило «в Стамбуле всегда брать NO следующего
градуса». Текущий кейс поддерживает прежнюю гипотезу
`ISTANBUL_NOAA_SETTLEMENT_UNDERREAD_BUCKET_MAY7` и является контрпримером к
слишком агрессивному post-peak upper fade из May13.

Learning fingerprint:

- `case_id`: `istanbul-2026-08-11-noaa-late-step-27c`
- `weather_regime`: late one-degree station print / N-NE wind
- `information_trigger`: LTFM high-water 26→27°C
- `failure_layer`: source-arrival timing + lifecycle accounting
- `failure_mode`: causal print reaches atomic after market reprice; invalidated
  lower-bucket HOLD retains stale positive mark
- `opportunity_status`: 27 alerted too late; 26 early captured
- `weather_edge`: mixed by candidate
- `timing_edge`: no for post-proof27
- `execution_edge`: no for post-proof27
- `evidence_grade`: source and books proven / official outcome pending
- `repair_hypothesis`: NOAA multi-source jump route plus hard lower-bucket
  invalidation in position state
- `repair_test_status`: forward_pending

## Следующий честный тест

Paper/shadow hypothesis `LTFM_NOAA_STEP_AND_INVALIDATION_V1`:

1. Измерять publish-to-capture latency NOAA/LTFM отдельно от observation time.
2. Эмитить station jump из retained aviation high-water, не только WU.
3. После print `T+1` немедленно переводить все exact `T` positions в
   `weather_invalidated`, current mark near-zero/NO_EVIDENCE даже без bid.
4. Сохранять последнюю хорошую цену только как `last_proven_pre_invalidation`,
   никогда не показывать её как current PnL.
5. Продолжать mirrored TP25/TP90-95/HOLD на новых entries и оценивать только по
   заранее заданным правилам.
6. Набрать минимум 20 LTFM station-days и отдельно считать late-step и
   failed-upper regimes.

Сохраняем правильные safeguards: exact station/date/unit, official-source
finality, min-order, fill, fees и запрет переносить будущий print назад.

## Статус

`post-proof 27°C cheap entry CONTRADICTED / early 26°C paper capture PROVEN /`
`official outcome pending / lifecycle repair forward_pending`.
