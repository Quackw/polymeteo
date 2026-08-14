# Пусан / RKPK — 2026-08-11, price-only окно YES 31°C

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить YES 31°C около
17¢ до поздней переоценки рынка, используя только сведения, доступные к
2026-08-11T05:10:47Z.

**Вердикт: PARTIAL.** Исполнимый стакан и ранее рассчитанная вероятность 31°C
доказаны независимо. Однако синхронного decision passport ровно на 05:10Z нет:
последняя сохранённая причинная поверхность относится к 04:36Z. Поэтому это
сильный пропуск повторной оценки, но не доказанная фактическая paper-сделка.

Статус случая: `partial`, paper/shadow only. Live, orders, risk и Telegram не
менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Пользовательский скрин `codex-clipboard-d7cdb733-4dce-44af-8459-a5b39b003ce6.png` | Рынок Пусана 11 августа; 31°C отображается около 99.8%, 32°C и нижние корзины — около нуля | Observed / high; не доказывает fill или официальный исход |
| Server68 `outputs/temperature_ladder_books/books_2026-08-11.jsonl` | Полный двухсторонний стакан YES 31°C в 05:10:47Z: bid 13¢, ask 17¢, 16 акций на лучшем ask, min order 5 | Corroborated / high |
| Server68 `outputs/weather_reprice_strategy_lab_v1/state.json` | Причинная поверхность при max 30°C: P(31)=0.42687441; поздняя station-jump оценка пришла при ask 99¢ | Corroborated / high |
| Server68 `outputs/station_max_jump_forward_cohort_v1/observations_2026-08-11.jsonl` | Скачок 30→31 зафиксирован в 06:11:17Z; атомарный стакан в 06:16:16Z уже показывал YES 31 ask 94¢ | Corroborated / high |
| Server68 `outputs/official_weather_closeouts/latest.json` | Официальный WU closeout ещё не наступил, `station_day_registered_closeout_not_due` | Corroborated / high |

Неизвестно: точное время скриншота, часовой пояс графика Polymarket и
официальный settlement. Значение 99.8% на странице не считается расчётом.

## Что происходило

Время станции: `Asia/Seoul` (UTC+9).

| UTC / Пусан | Что было известно тогда | Рынок YES 31°C | Действие Polymeteo |
|---|---|---:|---|
| 03:21 / 12:21 | RKPK достиг 30°C; причинная поверхность: P(30)=48.09%, P(31)=42.69%; прогрев продолжался | около 59¢ | 31°C отвергнут: дорогой, $1 не проходит min 5, edge отрицательный |
| 04:36 / 13:36 | max 30°C; `HEATING_LIMITED`, уже после ожидаемого окна; P(31)=42.69% сохранялась | до окна падения | Новый weather/phase trigger сохранён, но не образовал постоянный price watcher |
| **05:10:47 / 14:10:47** | fast source: current/max 30°C, `past_peak`; новых 31°C ещё нет | **bid 13¢ / ask 17¢**, top ask 16 акций | **Новой оценки не было: изменилась цена, но не weather/model trigger** |
| 05:25:45 / 14:25:45 | weather всё ещё не подтвердил 31°C | bid 23¢ / ask 40¢ | Возможный TP25 уже исполним: top bid 10 акций |
| 05:40:47 / 14:40:47 | source max всё ещё 30°C | bid 51¢ / ask 59¢ | Price move уже развился |
| 06:00:50 / 15:00:50 | fast и exact-history контуры ещё держали max 30°C | bid 94¢ / ask 97¢ | Рынок фактически закончил переоценку до нашего подтверждения |
| 06:11:17–06:16:16 / 15:11–15:16 | fast source впервые дал max 31°C; jump capture занял 10 секунд после запуска | bid 92¢ / ask 94¢ | `JUMP_CURRENT_YES` увидел событие слишком поздно; $1 не проходил min order |
| позже | current/max 31°C, температура начала снижаться | скрин показывает 31°C 99.8% | Официальный settlement всё ещё pending |

Поле `temp_max_24h_native=31` в 05:10Z не является причинным подтверждением
31°C в текущем локальном дне. Оно было 32°C ещё утром и затем снизилось до
31°C по мере движения rolling-24h окна. Существующий запрет использовать его
для денежного решения был правильным и должен сохраниться.

## Альтернативные объяснения

1. **Участники рынка получили более быстрый температурный сигнал.** Рынок
   поднялся до 94–97¢ примерно за 10 минут до первого retained fast-source
   значения 31°C. Это лучше всего объясняет финальную вертикальную переоценку,
   но конкретный внешний feed не установлен.
2. **Устойчивое price discovery, а не одиночная сделка.** Движение прошло через
   несколько двухсторонних состояний: 17¢ → 20¢ → 40¢ → 59¢ → 97¢. Большая
   глубина и повторные снимки противоречат объяснению одним тонким принтом.
3. **Модельный сигнал.** Run-matched слой уже давал 31°C 42.69%, но базовые
   AIFS/IFS/Herbie были холоднее (примерно 28–30°C). Поэтому модельный edge был
   не единогласным и не доказывает физическую причину движения.
4. **Скрин/UI stale.** Возможен для точного времени финального кадра, но не для
   самой траектории: серверные стаканы независимо подтверждают движение.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | partial | P(31)=42.69% была выше ask 17¢, но синхронный passport на 05:10Z отсутствует и официальный исход pending | Вероятность не была переиздана на свежем price snapshot |
| Timing edge | no | Рынок ушёл раньше retained source 31°C | Система ждала weather/model trigger и не реагировала на price-only dislocation |
| Execution edge | yes | ask 17¢, 16 акций top size; $1 покупал 5.882 акции при min 5; spread 4¢ | Не execution-фильтр, а отсутствие повторной оценки |

## Что взяли и упустили

- Реальных и live-сделок не было.
- Strategy Lab держит ранний YES 27°C и station-jump YES 29°C; они не являются
  выигрышным 31°C и пока не имеют official settlement.
- YES 31°C в 12:21 местного времени был правильно отфильтрован при ask около
  59¢: $1 не проходил min order и expected edge был отрицательным.
- YES 31°C в 14:10 местного времени — `missed by logic/observer coverage`:
  стакан стал дешёвым и исполнимым, но новая цена сама по себе не создавала
  trigger.
- Подтверждённый station jump 30→31 — `alerted too late`: ask уже 94¢.

## Ограниченные контрфакты

Все расчёты ниже используют только сохранённые стаканы и 5% fee formula.

| Сценарий | Вход | Выход | Результат | Валидность |
|---|---|---|---:|---|
| Фактический | нет YES 31°C | — | $0 по этой корзине | proven |
| Price-only replay | 05:10:47Z, $1 по 17¢, 5.882 акции, fee около $0.0415 | 05:25:45Z, bid 23¢, 10 акций top size | около **+$0.259** | executable counterfactual; decision synchrony partial |
| Более поздний TP | тот же вход | 05:40:47Z, bid 51¢ | около **+$1.885** | executable but exit-policy hindsight |
| HOLD | тот же вход | official settlement | pending | нельзя оценивать до официального исхода |
| Дисциплинированный no-trade | нет входа | — | $0 | безопасный baseline |

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `busan-2026-08-11-price-only-dislocation-31c`
- `station_icao`: `RKPK`
- `market_date`: `2026-08-11`
- `weather_regime`: late coastal heating / past expected peak / one-more-degree
- `information_trigger`: price-only dislocation before retained station jump
- `failure_layer`: signal / timing
- `failure_mode`: fresh executable ask change did not trigger re-evaluation
- `opportunity_status`: missed by logic; later alerted too late
- `weather_edge`: partial
- `timing_edge`: no
- `execution_edge`: yes
- `evidence_grade`: partial
- `repair_hypothesis`: re-evaluate fresh atomic prices against the latest still-valid causal weather passport
- `repair_test_status`: forward_pending

Ближайший сохранённый случай —
[`BUSAN_2026-08-03_LATE_WRONG_NO_38C.md`](BUSAN_2026-08-03_LATE_WRONG_NO_38C.md).
В обоих RKPK-случаях рынок развивал движение до позднего действия системы.
Но в кейсе 3 августа ранняя погода не сохранилась, поэтому строгая повторяемость
механизма пока только `1 matching prior / 1 comparable stored RKPK market-led
case`, с неполной причинностью.

Контрпример — Busan May 14 из `reports/analysis/operator_lesson_casebook.md`:
там station print 26°C появился раньше окончательной рыночной фиксации. Значит
нельзя заменять weather proof слепым следованием цене.

## Проверка прежнего исправления

- Jump atomic repair сработал технически: 30→31 был зафиксирован, а стакан снят
  атомарно. Но он не мог вернуть цену, уже ушедшую до station print.
- Exact min-order safeguard сработал правильно при позднем ask 94¢ и должен
  остаться.
- Ранний запрет использовать rolling `temp_max_24h_native` как локальный
  station-day proof также сработал правильно.
- Отдельный price-dislocation observer ещё не был установлен; status
  `forward_pending`, а не `fixed`.

## Следующий честный тест

Paper/shadow гипотеза `PRICE_ONLY_CAUSAL_REPRICE_V1`:

1. На каждом свежем atomic generation пересчитать только ранее причинно
   допустимые соседние exact buckets, даже если weather/model fingerprint не
   изменился.
2. Требовать свежий station/date/source passport, неизменный causal model
   fingerprint, двухсторонний стакан, полный $1 fill, min-order, fee/spread и
   положительный expected settlement edge.
3. Не использовать рынок как доказательство погоды и не разрешать
   `temp_max_24h_native` влиять на решение.
4. Набрать минимум 20 независимых station-days. Успех: положительный official
   HOLD PnL и положительный TP25 PnL без крупнейшего случая; провал: отрицательны
   обе политики или больше 10% сигналов нарушают evidence/execution contract.

До forward-серии production thresholds не менять.

## Статус

`partial / official outcome pending / forward repair pending`.
