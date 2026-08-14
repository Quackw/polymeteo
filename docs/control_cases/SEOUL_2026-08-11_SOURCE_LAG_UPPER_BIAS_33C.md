# Сеул / RKSI — 2026-08-11, source lag и верхний сдвиг калибровки

## Что проверяем

**Утверждение:** текущая калиброванная paper-стратегия Polymeteo имела
причинно обоснованный, положительный и исполнимый вход на $1 в YES 32°C до
переоценки рынка.

**Вердикт: CONTRADICTED.** Стакан YES 32°C по 20¢ был причинно сохранён и
ровно исполним на $1, но авторизованная run-matched поверхность давала этой
корзине только 10.16% против цены 20%. Сырой неавторизованный shadow-proxy
давал 35.35%. Поэтому существующая стратегия не могла честно купить 32°C:
она перенесла вероятность выше и открыла paper YES ≥37°C, а позднее — YES
33°C по 19¢. На скрине 32°C отображается около 99.8%, но официальный closeout
ещё pending.

Статус: `partial outcome / confirmed decision and execution evidence`.
Paper/shadow only; live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Пользовательский скрин `codex-clipboard-72dfa492-460c-47b9-a012-5eb2abdbc745.png` | Сеул 11 августа; 32°C отображается около 99.8%, 33°C и 34°C — ниже 1%; ранее 32/33/34 долго конкурировали | Observed / high для графика, не для fill или официального исхода |
| Server68 `outputs/temperature_ladder_books/books_2026-08-10.jsonl` | В 19:26:08Z YES 32°C имел bid 19¢ / ask 20¢, 1555 акций на лучшем ask, min order 5; $1 покупал ровно 5 акций | Corroborated / high |
| Server68 `outputs/weather_reprice_strategy_lab_v1/state.json` | Авторизованная P(32)=10.16%; actual paper entries: YES ≥37°C по 0.4¢ и YES 33°C по 19¢ | Corroborated / high |
| Server68 `config/station_model_calibration_run_matched_v1/RKSI_forecast_error_memory.csv` | Точная сигнатура имеет 24 независимых дня; средняя историческая ошибка +1.64594°C, sigma 1.03670°C | Corroborated / high |
| Server68 `outputs/temperature_ladder_books/books_2026-08-11.jsonl` | В 04:50Z retained source всё ещё max31/obs04:00, рынок уже ставил 32°C по 83¢; в 04:55Z пришёл obs04:30 с max32 | Corroborated / high |
| Server68 `outputs/official_weather_closeouts/latest.json` | `RKSI|2026-08-11` ещё `NO_EVIDENCE`, причина `station_day_registered_closeout_not_due` | Corroborated / high |

Неизвестно: точное время скриншота, часовой пояс шкалы Polymarket и
официальный settlement. Видимые 99.8% не равны официальному исходу.

## Что происходило

Станция: `RKSI`, время `Asia/Seoul` (UTC+9), market unit `C`, правило
`nearest_integer`.

| UTC / Сеул | Что было известно тогда | Рынок | Действие Polymeteo |
|---|---|---|---|
| 10 авг. 19:26 / 11 авг. 04:26 | current27, max28, clear; raw shadow P(32)=35.35%; run-matched P(32)=10.16%, P(≥37)=2.03% | YES32 bid19/ask20, top ask1555; YES≥37 ask0.4¢ | 32 не получил edge; открыт paper YES≥37, две зеркальные exit-policy ветки |
| 11 авг. 00:01 / 09:01 | current27, max28; raw P(32)=39.40% | YES32 22/24¢ | $1 покупал 4.17 акции и не проходил min5 |
| 01:55 / 10:55 | current/max29, clear, wind9kt | YES32 43/46¢ | winner-корзина уже дороже; run-matched поверхность оставалась смещённой вверх |
| 03:20 / 12:20 | current/max30, `afternoon_build`; raw P(32)=47.08% | YES32 40/45¢, YES33 22/27¢ | калиброванный слой давал около P32=10.10%, P33=26.96%, P34=34.06% |
| 04:00 / 13:00 | current/max31, `near_peak`, clear | YES32 53/57¢ | рынок начал выделять 32°C; $1 уже ниже min-order |
| 04:30–04:40 / 13:30–13:40 | retained source всё ещё obs04:00/max31 | YES32 ask61→75¢ | рыночная переоценка шла до поступления нового source row |
| **04:50:44 / 13:50:44** | retained source age50m: current/max31; adjusted distribution всё ещё выше raw forecast | YES32 bid80/ask83; **YES33 bid17/ask19**, top ask25 | **PAPER_ENTRY YES33**: 5.263 акции, fee$0.0405, total cost$1.0405, internal P33=28.45% |
| **04:55:46 / 13:55:46** | контур получил observation 04:30Z / 13:30 local с max32 | YES32 bid81/ask85, YES33 11/15¢ | факт 32°C пришёл через 5 минут после paper-входа 33°C |
| 05:05 / 14:05 | max32, `past_peak` | YES32 91/92¢ | выгодное раннее окно закончилось |
| 08:40 / 17:40 | max32, температура30, `STALLING` | YES32 99.7/99.8¢; YES33 0.2/0.3¢ | официальный closeout всё ещё pending |

Run-matched слой не является технически `BROKEN`: его exact signature,
manifest, 24 строки и причинная доступность доказаны. Ошибка этого дня —
**режимная**: историческая средняя поправка +1.65°C подняла сырой forecast
около 32.34°C к центру около 33.99°C. Снимок показывает, что в этом случае
сырая центральная оценка была ближе к отображаемому лидеру.

## Альтернативные объяснения

1. **Участники рынка увидели RKSI 32°C быстрее нашего контура.** Observation
   04:30Z появился у нас только в capture 04:55Z, тогда как YES32 рос
   61→75→83¢. Это лучше всего объясняет финальный рывок.
2. **Run-matched bias не совпал с текущим coastal-path режимом.** Исторические
   24 дня в среднем требуют +1.65°C к AIFS/IFS, но 11 августа ясный день
   остановился на отображаемых 32°C. Это объясняет выбор 33/34/upper tail.
3. **Thin-book или одиночная сделка.** Слабо: движение подтверждено повторными
   двухсторонними книгами, а в раннем окне YES32 на ask20 было 1555 акций.
4. **Скрин/UI или settlement mismatch.** Возможен только для финального
   статуса: официальный closeout ещё не наступил. Он не объясняет сохранённые
   книги и station observation.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | no для текущей калиброванной стратегии; raw-control partial | Authoritative P32=10.16% против ask20; raw proxy P32=35.35% | all-time run-signature bias не учитывал текущий coastal heating path |
| Timing edge | no | max32 observation04:30 поступил в capture04:55; рынок уже дал ask83 в04:50 | source-arrival lag + price move не остановили upper contrarian |
| Execution edge | yes | ask20, top ask1555, $1=5 акций, min5, bid19 | выигрышная корзина была исполнима, но не прошла signal/calibration layer |

## Что взяли и упустили

- Live и реальные ордера отсутствуют.
- YES32 по 20¢: `missed by logic/calibration`; исполнение доказано, но raw
  probability была shadow-only и не могла авторизовать текущую стратегию.
- YES≥37 по 0.4¢: `captured and executable paper`, один сигнал с двумя
  policy mirrors. Если официальный исход будет 32°C, HOLD cost потеряет
  $1.0498; пока это не realized result.
- YES33 по 19¢: `captured and executable paper`, также две policy mirrors.
  По текущему bid0.2¢ его исполнимый mark около **−$1.0305** на один
  независимый $1 candidate; официальный HOLD pending.
- YES32 после ask24¢: при $1 в основном не проходил min5; позднее по 83–99¢
  был правильно недоступен как дешёвый новый вход.
- Early-tail YES31 и station-jump YES30 существовали в других
  экспериментальных контурах и не являются дополнительными независимыми
  ставками одной стратегии; оба не попали в отображаемый лидер32.

## Ограниченные контрфакты

| Сценарий | Информация | Вход | Результат | Валидность |
|---|---|---|---|---|
| Фактическая calibrated paper lane | Только тогда доступные exact signature + book | YES≥37 по0.4¢; позднее YES33 по19¢ | official pending; текущий mark33 около−$1.0305 | proven paper accounting |
| Raw-control YES32 | Синхронный raw proxy35.35%, book20¢, max28 | $1 /5 акций, fee$0.04 | при текущем bid99.7¢ около **+$3.944**; HOLD при official32 около+$3.96 | executable forward counterfactual; raw probability не авторизована |
| Ожидать fresh source после движения | Не входить по старому obs04:00 | no33 до capture04:55 | $0 вместо текущего отрицательного mark | causal risk-control; точное альтернативное решение не replayed |
| Дисциплинированный no-trade | Не доверять ни raw, ни stale-source contrarian | нет входа | $0 | safe baseline |

Контрфакт YES32 не доказывает новую прибыльную стратегию: выбранное по
известному позднее лидеру наблюдение должно пройти forward cohort без
winner-selection.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `seoul-2026-08-11-source-lag-upper-bias-33c`
- `station_icao`: `RKSI`
- `market_date`: `2026-08-11`
- `claim_under_test`: current calibrated paper strategy had a positive-edge,
  $1-executable YES32 before repricing
- `weather_regime`: clear coastal heating, midday stall, one-more-degree then cooling
- `information_trigger`: model/run calibration plus delayed station observation
- `failure_layer`: weather reasoning / calibration / timing
- `failure_mode`: all-time bias shifted probability upward while source lagged the decisive print
- `opportunity_status`: YES32 missed by logic/calibration; YES33 captured but adverse
- `weather_edge`: no (`raw-control partial`)
- `timing_edge`: no
- `execution_edge`: yes
- `evidence_grade`: partial (official outcome pending)
- `repair_hypothesis`: `COASTAL_PATH_CONDITIONAL_CALIBRATION_V1`
- `repair_test_status`: `forward_pending`

Ближайшие случаи:

1. [`SEOUL_2026-07-30_COASTAL_PLATEAU.md`](SEOUL_2026-07-30_COASTAL_PLATEAU.md)
   — тот же RKSI и морской режим. Но 11 августа после приблизительно часа на
   31°C всё же пришёл 32°C. Это **ослабляет** правило, если 60–90 минут
   plateau использовать без режима ветра, облачности и оставшегося времени.
2. [`BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md`](BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md)
   — второй корейский случай того же дня, где рынок победившей по скрину
   корзины ушёл раньше retained source confirmation. В узком cohort
   `Korea / 2026-08-11 / retained-source-lag screenshots` совпадение **2/2**;
   этого недостаточно для изменения production cadence.

Предыдущая гипотеза `PRICE_ONLY_CAUSAL_REPRICE_V1` получает поддержку только
как **risk trigger**: резкое движение лидера должно повторно проверить или
временно остановить противоположный upper contrarian со старым source. Этот
кейс не доказывает, что нужно слепо покупать рыночного лидера.

Сохранить обязательные safeguards: market price не является weather proof,
min-order не снимается, official settlement не подменяется 99.8% на скрине.

## Проверка прежнего исправления

- Exact run-signature identity и causal truth contract сработали технически.
  Случай показывает ограничение статистического режима, а не подмену версии.
- Atomic book capture и min-order доказали реальную исполнимость раннего32 и
  позднего33.
- Source/day alignment был правильным, но допустимая freshness не защитила
  вход33 от 50-минутного старого observation непосредственно перед новым print.
- `CURRENT_BUCKET_REACHED_AND_PLATEAUED` здесь `weakened`: простой plateau31
  не был окончательным потолком.

## Следующий честный тест

Paper/shadow `COASTAL_PATH_CONDITIONAL_CALIBRATION_V1`:

1. Для RKSI и других coastal stations сохранять параллельно:
   - текущую exact run-matched поверхность;
   - raw-run control;
   - residual, условный по local hour, running-max gap, heating rate,
     ветру/облачности и source age.
2. При upper-contrarian входе (`target >= running_max+2`) после local noon и
   source age выше обычной station cadence не запрещать наблюдение, но
   выделять отдельную freshness-aware policy и ждать следующий source print.
3. Любое сильное price-only движение используется только как trigger для
   новой оценки, не как доказательство погоды.
4. Набрать минимум 20 независимых coastal station-days. Сравнить official
   log loss/Brier, exact hit rate, HOLD PnL и TP25 PnL для current-calibrated,
   raw-control и conditional-residual без top1.
5. Успех: conditional lane улучшает official log loss и after-cost PnL без
   роста evidence/min-order нарушений. Провал: нет улучшения или edge держится
   только на одном winner.

До forward-серии production thresholds и live поведение не менять.

## Статус

`partial / displayed winner 32°C / official outcome pending / calibration and source-lag repair forward_pending`.
