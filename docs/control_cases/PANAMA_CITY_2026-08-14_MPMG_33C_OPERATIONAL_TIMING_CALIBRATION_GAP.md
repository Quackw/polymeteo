# Панама, 14 августа 2026 — 33°C: operational timing был, paper-кандидата не было

## Что проверяем

**Claim:** к 17:33:49Z Polymeteo имела достаточно причинно сшитой и
settlement-authorized информации, чтобы открыть исполнимую paper-позицию
`YES 33°C` дешевле 20¢.

**Verdict: CONTRADICTED, high confidence.** Две части совпали по времени:
operational источник уже показал 33°C, а сохранённый стакан ещё давал
минимально допустимую покупку около 19¢. Но они не были сведены в одну atomic
generation, settlement-family receipt ещё не авторизовал 33°C, а MPMG не имела
run-matched model values. Поэтому main Cycle 4 не имел права и технической
возможности сформировать кандидата. Реального и paper-входа не было.

Это не означает, что движения нельзя было увидеть. Это означает более узкое:
физическое наблюдение и исполнимый рынок существовали одновременно, но
доказательный входной контур между ними не замкнулся.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot `codex-clipboard-9d6bfed6-f420-470f-bf94-f40f7f15424d.png`, SHA-256 `2755…de2` | 33°C отображается 99.4%, 34°C — 2%; поздний ступенчатый переворот | observed / high для финального UI, не для исполнения |
| server68 `outputs/temperature_ladder_books/books_2026-08-14.jsonl` | exact MPMG/date/token книги, bid/ask, $1 VWAP, min size, generation IDs | corroborated primary / high |
| server68 `outputs/station_max_jump_forward_cohort_v1/observations_2026-08-14.jsonl` и state | operational max advances и причины observation-only | frozen forward receipt / high |
| server68 `outputs/weather_reprice_strategy_lab_v1/evaluation_archive.sqlite3` | 12 MPMG evaluations, candidate `{}`, `model_values_c=[]`, reject reasons | frozen causal archive / high |
| server68 WU intraday receipt/passport | exact MPMG observations и first-seen clock; authority staleness | corroborated primary / high |
| Official closeout passport | `station_day_registered_closeout_not_due` | corroborated / high |

Скрин сделан примерно в `2026-08-14T19:39:01Z` по mtime файла, то есть в
14:39:01 `America/Panama`. Часовой пояс подписей графика без cursor остаётся
`pending`; он не используется для причинных выводов.

## Что происходило

Все местные времена — `America/Panama` (UTC−5).

| UTC / local | Что было известно тогда | Рынок YES33 | Действие Polymeteo |
|---|---|---|---|
| 13:00Z / 08:00 | exact WU MPMG 29°C | около 40¢; $1 меньше min5 | no candidate |
| 14:00Z / 09:00 | MPMG 30°C | примерно 32–42¢; min5 не проходил | no candidate |
| 15:00Z / 10:00 | MPMG 31°C | bid/ask около 22/40¢; min5 не проходил | jump observation only |
| 16:00Z / 11:00 | MPMG 32°C | рынок ещё волатилен; $1 обычно меньше min5 | next-degree наблюдался, entry запрещён |
| 17:05:40Z / 12:05 | settlement-authorized max всё ещё не 33°C | bid/ask 8/19¢; $1 VWAP 19.047619¢, 5.25 shares, min5 пройден | физически исполнимо, но causal 33 ещё не авторизован |
| 17:23:54Z / 12:23 | fast operational source показал max33 | сохранённая дешёвая зона ещё не закончилась | только operational факт |
| 17:33:49Z / 12:33 | trigger 33 захвачен | retained quote около 19¢; exact same-generation atomic pair отсутствовал | `exact_atomic_event_missing`; paper fill не создан |
| 18:00Z / 13:00 | settlement-family ряд MPMG содержит 33°C | к 18:05 bid/ask уже 74/75¢ | observation ещё не была получена системой |
| 18:50:07Z / 13:50 | exact settlement-family 33 впервые увидена | около 81–82¢ и $1 уже ниже min5 | authority пришла после дешёвого окна |
| 19:30–19:40Z / 14:30–14:40 | official closeout ещё не due | ask 99–99.8¢; screenshot 99.4% | поздний вход не имеет edge и не проходит min5 |

Нельзя переносить WU 13:00 observation назад на 12:05. Поэтому дешёвое окно
17:05 — доказанная исполнимость рынка, но не доказанный settlement-authorized
weather edge. Operational 33 в 17:23:54 — отдельный быстрый факт, разрешённый
только для shadow-наблюдения.

## Альтернативные объяснения

1. **Рынок отреагировал на быстрое погодное обновление раньше settlement
   collector.** Лучше всего согласуется с operational 33 и последующим ростом.
2. **Тонкий стакан/отдельные сделки усилили позднюю ступень.** Возможны, но
   против полного объяснения говорят сохранённые двухсторонние книги и рост
   19→75→82→99¢, а не один UI tick.
3. **Скрин или график устарел.** Не объясняет независимую последовательность
   timestamped books; для точного graph timezone всё ещё остаётся ограничением.
4. **MPTO/другая станция дала ложный 33.** Текущий exact binding — MPMG, MPTO
   исключена. Это объяснение не поддержано.

## Три преимущества

- **Weather edge: unknown/partial.** Operational MPMG 33 был своевременным, но
  probability surface отсутствовала и settlement-family подтвердила его позже.
- **Timing edge: да для operational shadow; нет для authority-safe Cycle 4.**
  Fast source и дешёвая книга пересеклись, официальный receipt — нет.
- **Execution edge: да в ограниченном окне.** В 17:05:40Z $1 полностью покупал
  5.25 shares по VWAP 19.047619¢ при min size 5. Это не paper fill и не PnL.

## Что взяли и упустили

- Main `weather_reprice_strategy_lab_v1`: 12 оценок MPMG, все
  `REJECTED_FINAL`; причины включают `event_source_status_incomplete`,
  `signal_candidate_bucket_missing`, `signal_retry_window_expired`.
- Probability surface: `model_values_c=[]`, `probabilities={}`; поэтому модель
  не выбирала соседнюю корзину — она вообще не выдала MPMG-кандидата.
- Station-jump: переход увиден, но atomic event/book generation не сошлись;
  status — **captured operationally, execution independently proven, paper
  linkage unproven**.
- `PRE_REACHED_NEXT_DEGREE_FLIP`: MPMG position отсутствует; это не честный
  тест формулы из-за model/source incompleteness.
- `TERMINAL_REACHED_RECEIVER`: MPMG position отсутствует.
- Actual realized paper TP: `$0`.
- Open mark: `$0`, потому что позиции нет.
- Official settlement/PnL: `NO_EVIDENCE`, closeout ещё не наступил.

Теоретический путь 19→99¢ не является нашей прибылью. Он показывает стоимость
незамкнутой связи между быстрым наблюдением и paper execution, а не результат.

## Связь с прошлыми случаями

Fingerprint:

- `case_id`: `panama-city-2026-08-14-mpmg-33c-operational-timing-calibration-gap`;
- `station_icao`: `MPMG`;
- `weather_regime`: heating to afternoon plateau;
- `information_trigger`: fast operational max advance 32→33;
- `failure_layer`: model readiness + atomic timing;
- `failure_mode`: exact station covered, but no run-matched calibration and no
  same-generation operational trigger/book pair;
- `opportunity_status`: missed by calibration/atomic pairing; correctly
  quarantined by settlement authority;
- `weather_edge`: unknown/partial;
- `timing_edge`: operational yes, authority-safe no;
- `execution_edge`: yes for the retained window;
- `evidence_grade`: partial, official pending;
- `repair_hypothesis`: separate forward-only MPMG calibration plus atomic
  fast-source shadow, never fast-source settlement substitution;
- `repair_test_status`: coverage supported; model closure forward_pending.

Ближайший прямой кейс —
`panama-city-2026-08-11-mpmg-coverage-omission-33c`. Тогда MPMG и событие
полностью отсутствовали. Сейчас exact event/station/books/source есть, поэтому
coverage/identity repair поддержан: **1/1** независимый Panama day после
ремонта прошёл exact MPMG coverage без MPTO contamination. Но ожидавшаяся
run-matched калибровка не появилась, и это не даёт назвать систему готовой.

Похожие authority-lag случаи 14 августа есть в Guangzhou и Qingdao, но Панама
не входит в строгий одинаковый denominator: здесь одновременно присутствует
MPMG calibration gap. Их нельзя складывать как один доказанный механизм.

Сохраняем защиту: fast/operational источник не подменяет settlement station;
min order, station identity, generation identity и official closeout остаются
обязательными.

## Проверка прежнего исправления

- exact Panama market покрыт: **supported**;
- exact settlement station MPMG, не MPTO: **supported**;
- books и source rows сохраняются: **supported**;
- run-matched MPMG calibration: **forward_pending / отсутствует**;
- один atomic trigger+book для fast max advance: **forward_pending**;
- прибыльность Cycle 4: **NO_EVIDENCE**.

## Следующий честный тест

Не менять текущую Cycle 4 формулу задним числом. Создать отдельную activation
boundary для MPMG только после накопления run-matched samples и вести две
непересекающиеся shadow-линии:

1. settlement-authorized main candidate — только свежий exact WU receipt;
2. operational timing diagnostic — fast MPMG max advance + тот же atomic book,
   без paper PnL attribution и без права подменять settlement.

Forward-метрика: на следующих минимум двух MPMG station-days считать
`trigger observed → atomic book`, min-order-compliant окна, долю появившихся
model candidates, official bucket accuracy и after-cost paper результат.
Остановка/rollback: любая MPTO contamination, generation mismatch, stale
receipt, отсутствующий model run или использование будущего observation.

## Статус

`partial`: движение, operational timing и исполнимое окно подтверждены;
official settlement и прибыль не подтверждены. Live/orders/risk/Telegram не
включались и этим разбором не разрешаются.
