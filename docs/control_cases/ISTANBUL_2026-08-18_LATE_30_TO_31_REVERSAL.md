# Стамбул / LTFM — 2026-08-18, исполнимый exact-next 31°C не заменил старые 28/29°C

## Что проверяем

**Claim:** Polymeteo мог причинно и исполнимо купить YES 31°C после того, как
settlement-authorized LTFM достиг 30°C, но до позднего рыночного переворота
30→31°C.

**Вердикт: PARTIAL.** Причинное погодное состояние, точная identity и
исполнительное окно доказаны: первая совместная книга после print 30°C была в
`11:30:48Z`, а в `11:35:42Z` YES31 имел `bid 11¢ / ask 12¢` и около `$551.58`
ask-depth. К `12:20:42Z` bid вырос до 90¢. Однако ни одна активная стратегия не
создала paper-позицию YES31. Новый `EXACT_BUCKET_BOUNDARY_REMAINING_HEAT_V1`
активирован только в `12:26:32Z`, после основного движения, поэтому этот случай
не может доказать или опровергнуть новый ремонт. Official settlement pending.

## Доказательства

- Скрин `codex-clipboard-1009f9bf-ca7c-4161-b2b2-bf2a352d1633.png`, capture
  mtime `2026-08-18T12:40:58Z`, SHA-256
  `1f405988f94a04d75fb3517c68e17c6dec5c6496a800e71a6996b119f883524a`:
  31°C — 86%, 32°C — 13.0%, 30°C и 33°C — <1%; график показывает позднее
  падение 30°C и резкий переход в 31°C.
- `server68:outputs/temperature_ladder_books/books_2026-08-18.jsonl`:
  LTFM/date/C/token books каждые пять минут, NOAA observation time, retained max,
  bid/ask и depth.
- В `11:30:48Z` источник уже содержал observation `11:20Z`, current/max 30°C;
  YES31 `15/35¢`. В `11:35:42Z` та же причинная max30 давала YES31 `11/12¢`,
  ask-depth `$551.579`. В `12:20:42Z` YES31 был `90/93¢`.
- В `12:40:44Z` NOAA уже содержал observation `12:20Z`, current/max 31°C;
  YES31 `84/90¢`, YES32 `10.1/16.7¢`.
- `server68:outputs/adaptive_minimum_receiver_paper_v1/state.json`: ранее этот
  station-day открыл YES28 в `08:02:44Z` по 5.6¢; target был достигнут, затем
  инвалидирован новым high в `09:12:50Z`; новой позиции YES31 не создано.
- `server68:outputs/pre_rotation_market_lag_receiver_v2/journal_2026-08-18.jsonl`:
  ранее был открыт YES29 в `09:16:04Z` по среднему 17.8295¢ на `$10`; это другой,
  пересекающийся риск, а не позиция в YES31.
- `server68:outputs/exact_bucket_boundary_remaining_heat_v1/state.json`:
  activation boundary `2026-08-18T12:26:32.318130Z`; LTFM opportunity отсутствует.

## Что происходило

| UTC / Стамбул | Что было известно тогда | Рынок / действие |
|---|---|---|
| 08:02 / 11:02 | settlement-authorized max27 | Старый adaptive receiver купил YES28 по 5.6¢ |
| 08:38 / 11:38 | LTFM достиг 28°C | YES28 target reached; это не official settlement и не YES31 |
| 09:12–09:16 / 12:12–12:16 | high поднялся выше 28; max29 | YES28 инвалидирован; lag-v2 открыл отдельный YES29 по 17.83¢ |
| 11:30 / 14:30 | observation 11:20Z доказывает LTFM max30 | YES31 15/35¢; exact-next 31 причинно известен |
| 11:35–11:40 / 14:35–14:40 | max30 сохраняется | YES31 11/12¢ с достаточной глубиной; paper-вход технически исполним |
| 12:15 / 15:15 | max30 всё ещё последняя известная отметка | YES31 28/58¢; окно ещё существует, но spread широкий |
| 12:20 / 15:20 | источник книги всё ещё показывает max30 | Рынок переворачивается: YES31 90/93¢, YES30 ask1¢ |
| 12:26 / 15:26 | запускается новый boundary cohort | Слишком поздно для атрибуции уже прошедшего окна; старые observations baseline |
| 12:40 / 15:40 | observation 12:20Z показывает max31 | YES31 84/90¢; YES32 остаётся 10.1/16.7¢; screenshot 86/13 |

Позднее подтверждение 31°C не протекает назад: причинное основание покупать
exact-next существовало уже при доказанных 30°C. Но вывод о финальном победителе
пока остаётся неофициальным.

## Альтернативные объяснения

1. **Рынок поздно отреагировал на достижение/приближение 31°C — наиболее
   вероятно.** Max30 и дешёвый YES31 были сохранены до repricing; затем рынок
   перевернулся ещё до попадания print31 в книгу.
2. **Ротация была вызвана внешним источником быстрее NOAA receipt — возможно.**
   Это объясняет, почему цена ушла в `12:20Z`, а LTFM print31 появился в нашей
   совместной книге лишь в `12:40Z`; нужен точный publish/arrival trace.
3. **Тонкий стакан или одиночная сделка — ослаблено.** До движения ask-depth
   превышал `$500`, а после движения bid90¢ был не только графическим midpoint.
4. **31°C ещё может проиграть 32°C — возможно.** Скрин оставляет 32°C на 13%, а
   official closeout отсутствует; это не отменяет доказанное TP-движение YES31.

## Три преимущества

- **Weather edge: PARTIAL.** Max30 и exact-next31 были известны; дальнейший
  переход подтвердился, но official winner ещё pending.
- **Timing edge: PROVEN для окна.** Исполнимый ask12¢ существовал примерно за
  45 минут до bid90¢.
- **Execution edge: PROVEN для входа, UNPROVEN для полного выхода.** Minimum 5
  shares стоил около `$0.60`, ask-depth был достаточным; точный full-position
  sell VWAP/fee на пике не восстановлен.

## Что взяли и упустили

- **Взяли ранее:** YES28 и YES29 в отдельных paper/shadow линиях. Они относятся
  к тому же station-day и не складываются как независимые стратегии.
- **Не взяли:** правильный последующий exact-next YES31 после max30.
- **Теоретическое движение:** ask12¢ → поздний bid90¢; это не paper PnL, потому
  что позиции и exit receipt не было.
- **Realized paper TP YES31:** `$0`.
- **Open mark YES31:** отсутствует, позиции не было.
- **Official settlement/PnL:** pending / `$0` закрытого доказательства.
- **Классификация:** missed by lifecycle/replacement coverage; не minimum-order,
  не отсутствие книги и не settlement-identity mismatch.

## Связь с прошлыми случаями

- `istanbul-2026-08-17-pre-rotation-lag-25c-capture`: положительный контроль —
  reached bucket был куплен до ротации и имел причинный TP trail.
- `istanbul-2026-08-11-noaa-late-step-27c`: родственный late-source механизм,
  но там подтверждение пришло после полезного дешёвого окна.
- Hong Kong 18-Aug: сходный lifecycle gap — старая корзина инвалидирована, но
  station-day не был освобождён для актуального exact-next; HKO получил отдельный
  replacement repair.
- Seoul/Wellington/Guangzhou 18-Aug: соседняя/верхняя корзина продолжала жить
  после того, как правильная reached/exact-next корзина становилась доступна.

В reviewed LTFM cohort теперь 7 station-days; причинное исполнимое окно до
заметного repricing доказано минимум в `2/7` (`2026-08-17`, `2026-08-18`). Один
взят, один пропущен. Это малая выборка и не доказывает прибыльность стратегии.

## Проверка прежнего исправления

- Adaptive minimum sizing **работал**: YES28 был исполнен на `$1`; значит
  fixed-$1/minimum-order не причина пропуска YES31.
- HKO replacement repair не применим к LTFM и не считается сломанным.
- Новый exact boundary remaining heat layer активирован после окна, поэтому его
  `repair_test_status = not_tested`, а не failed.
- Correct safeguards остаются: exact station/date/unit/token identity,
  settlement authority, causal book generation, VWAP/depth/fee и economic dedup.

## Следующий честный тест

Frozen forward hypothesis `GENERIC_INVALIDATED_TARGET_REOPEN_V1`:

1. После физической инвалидизации старого target освобождать только модельный
   station-day lock, не удаляя старую позицию и её PnL.
2. Заново оценивать только current или exact-next по свежему authorized max и
   remaining-heat state; +2 и дешёвый tail запрещены.
3. Создавать новую paper-позицию лишь на новой causal generation с полным
   minimum/VWAP/depth/fee receipt.
4. Экономически дедуплицировать все корзины одного station-day и показывать их
   как последовательные replacements, а не суммируемые победы.
5. Проверять минимум 20 новых replacement windows; успех — больше правильных
   TP25/50/90 при неизменном official loss rate, failure — повторные upper-tail
   покупки или смешение когорт.

## Learning fingerprint

- `case_id`: `istanbul-2026-08-18-late-30-to-31-reversal`
- `station_icao`: `LTFM`
- `market_date`: `2026-08-18`
- `claim_under_test`: causal executable YES31 after authorized max30 before repricing
- `weather_regime`: late afternoon continuation after apparent plateau
- `information_trigger`: LTFM high-water 29→30, later 30→31
- `failure_layer`: lifecycle / signal coverage
- `failure_mode`: invalidated older target did not reopen station-day for current exact-next
- `opportunity_status`: missed by logic/lifecycle; entry executable
- `weather_edge`: partial
- `timing_edge`: yes
- `execution_edge`: yes for entry / unknown for full exit
- `evidence_grade`: confirmed causal entry window; official pending
- `repair_hypothesis`: generic invalidated-target exact-next reopen, forward-only
- `repair_test_status`: not_tested; new boundary layer also not_tested due late activation

## Статус

**PARTIAL overall / PROVEN causal timing window / PROVEN executable entry /
paper position absent / official settlement pending.**

Live trading, orders, risk и Telegram не менялись.
