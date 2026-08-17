# Пусан / RKPK — 2026-08-17, ранний YES 26°C и поздний settlement-print

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо зафиксировал paper-вход в
YES 26°C дешевле 20¢ до роста этой корзины выше 95%.

**Вердикт: PROVEN.** В frozen forward cohort есть `$1` paper receipt по
среднему ask 19.4¢ с полным исполнением и minimum order; позднее причинный
стакан давал bid 93.3¢ с достаточной глубиной, а пользовательский скрин
показывает 26°C по 95.7%. Это доказывает захват движения, но **не официальный
исход и не realized TP**: WU closeout ещё не наступил, а данная линия хранит
позицию до official exact-token payout.

## Доказательства

| Источник | Что видно/доказано | Класс / уверенность |
| --- | --- | --- |
| Скрин full market `codex-clipboard-183d726a-7c0a-4d92-9c80-154356f30a19.png`, SHA-256 `1019e047...c3a20d` | 26°C 95.7%, 27°C 4%, 28°C 1.1%; поздний вертикальный переход в 26°C | Observed / high; не доказывает fill или settlement |
| Скрин YES25 `codex-clipboard-dbcf34e7-580b-4cbc-af5d-ce0db94037b5.png`, SHA-256 `a0c028b5...9a76d2` | YES25 поднимался примерно до 75–90%, затем упал почти к нулю | Observed / high; точные cursor clocks и bid отсутствуют |
| Новый full-market скрин `codex-clipboard-64ac791b-f83a-4548-984e-7bfc21365338.png`, SHA-256 `21f722922edbb0408858dd56231b1e3d5ee577e155aa123dd405a2b71af514ae` | 26°C 99.9%, 28°C 1%; поздний лидер26 устойчив после кратких провалов | Observed / high; official settlement по-прежнему не due |
| Новый YES25 скрин `codex-clipboard-726657bc-db26-4566-b966-1f31e7c3792c.png`, SHA-256 `13f5d93a46372d78b6bb3656e3b927616c1d154b396b8fd2499a565c1e64942a` | независимое подтверждение transient YES25 примерно 60–90% перед падением к0 | Observed / high для направления, execution exit unproven |
| server68 `station_max_jump_forward_cohort_v1/state.json` | 16 августа 18:14:43Z: YES26 `$1` paper entry, avg ask19.4¢, 5.15463918 shares, fee4.03¢, total cost `$1.0403` | Corroborated / high |
| Тот же frozen receipt | 16 августа 18:14:43Z: YES25 `$1` paper entry, avg ask6.9¢, 14.49275362 shares, fee4.655¢, total cost `$1.04655` | Corroborated / high; отдельный overlapping token |
| server68 atomic receipt 17 августа 10:09:56Z | YES26 bid93.3¢, ask96.2¢, bid depth `$166.66`; позиция полностью markable | Corroborated / high |
| server68 `wu_intraday_station_observations/latest.json` | RKPK 25°C в 13:00 local; 26°C впервые в retained settlement history в 18:49 local / 09:49Z | Corroborated / high; provisional, not final |
| server68 Cycle 6 / rotation / lag states | Ни один из трёх текущих основных контуров не открыл RKPK 17 августа | Corroborated / high |
| server68 official closeout passport | `station_day_registered_closeout_not_due`, official max отсутствует | Corroborated / high |

Скрины записаны файловой системой около 10:52:27–10:52:44Z. Часовой пояс
графика Polymarket и точные cursor timestamps неизвестны.

## Что происходило

Пусан: `Asia/Seoul`, UTC+9.

| UTC / local | Что было известно | Рынок/исполнение | Действие системы |
| --- | --- | --- | --- |
| 16 Aug 18:13 / 03:13 | settlement-station high-water 23→24°C; до ожидаемого peak оставалось много часов | YES24 avg2.46¢, YES25 6.9¢, **YES26 19.4¢** | broad jump cohort записал три отдельные overlapping paper baskets; YES26 полностью исполним на `$1` |
| 17 Aug 04:00–04:24 / 13:00–13:24 | station history достигла 25°C; peak window | YES25 avg30¢, YES26 avg39.2¢, YES27 avg22¢; `$1` не достигал min5 | корректный no-entry по minimum order |
| 06:00–09:07 / 15:00–18:07 | история колебалась 24–25°C, нового high не было | YES25 пережил большой временный подъём и начал падать; точный bid-путь из скрина неизвестен | Cycle6 не получил подтверждённого transition-кандидата |
| 09:49 / 18:49 | settlement-aligned RKPK впервые напечатал 26°C | рынок уже был в поздней переоценке | полезная информация пришла слишком поздно для нового дешёвого YES26 |
| 10:02–10:10 / 19:02–19:10 | receiver увидел max25→26, уже далеко после peak window | YES26 bid93.3/ask96.2; YES27 ask6¢ | broad jump line открыла новые observation/paper ветви YES27/YES28 и NO26; Cycle6/rotation/lag не вошли |
| 10:52 / 19:52 | официальный closeout ещё не due | скрин: 26°C 95.7%, 27°C4%, 28°C1.1% | ранний YES26 имеет положительный open mark; realized и official PnL отсутствуют |

На доказанном bid93.3¢ ранний YES26 имел приблизительный after-fee open mark
`+$3.7529` на вложенные `$1.0403` (`+360.75%`). Это **open mark**, не TP и не
official settlement.

## Альтернативные объяснения

1. **Поздний новый settlement-station print 26°C вызвал финальный переход.**
   Сильнейшее объяснение: retained observation 26°C появилась в 09:49Z, почти
   одновременно с поздней вертикалью.
2. **Рынок или более быстрый погодный feed предвосхитил print.** График двигался
   и раньше, но без cursor timestamps нельзя измерить lead/lag по скрину.
3. **Тонкий рынок/одиночные сделки.** Для самого раннего и позднего YES26 это
   слабее: причинные книги доказывают полный `$1` вход и достаточную bid depth.
   Для пиков YES25 точное исполнение выхода остаётся неизвестным.
4. **UI staleness.** Возможен для последней десятой процента, но не объясняет
   независимые server68 books и station observations.

## Три преимущества

| Edge | Статус | Доказательство | Ограничение |
| --- | --- | --- | --- |
| Weather | partial | ранняя broad +2 корзина включала будущего лидера26 | это корзина из широкого набора, а не доказанный точный selector; official pending |
| Timing | yes для broad observer; no для Cycle6 | paper YES26 появился за ~15ч35м до settlement 26°C print | Cycle6/rotation/lag не создали opportunity |
| Execution | yes | полный `$1` fill по19.4¢; поздний bid93.3¢ и большая depth | TP не был реализован этой hold-only линией |

## Что взяли и упустили

- `captured and executable`: ранний shadow/paper YES26 по19.4¢.
- `captured and executable entry, exit unproven`: ранний YES25 по6.9¢. Новый
  скрин подтверждает сильный transient, но не реальный bid/depth на вершине.
- `captured but not realized`: движение YES26 до исполнимого bid93.3¢; позиция
  не имеет TP receipt, поэтому прибыль пока только open mark.
- `visible, execution unproven`: временный подъём YES25 на графике; ask history
  достигал93.5¢, но скрин не доказывает bid exit.
- `missed by current main logic`: Cycle6 transition, rotation и lag receiver не
  взяли Пусан. Успех принадлежит отдельному broad station-jump observer и не
  может быть приписан Cycle6.
- Поздние YES27/YES28/NO26 — overlapping branches после print; их нельзя
  складывать с ранним YES26 или называть новым независимым edge.
- YES25 и YES26 также принадлежат одному station-day: их paper receipts реальны,
  но PnL нельзя складывать без единого capital/lifecycle ledger. Возможный TP25
  не считается realized только по графику.

## Контрфакты

| Сценарий | Разрешённая информация | Результат | Валидность |
| --- | --- | --- | --- |
| Фактический broad paper | receipt18:14Z, YES26 avg19.4¢ | open mark около `+$3.7529`; official pending | PROVEN open mark, не realized |
| Дисциплинированный no-trade | без выбора широкой +2 корзины | `$0` | валидный baseline |
| TP по графическому максимуму | будущий график/нет точного bid clock | не рассчитывается | hindsight, отклонён |
| Сложить YES24+25+26 как три прибыли | overlapping один station-day | запрещено | экономически неверно |

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `busan-2026-08-17-early-26c-capture-late-settlement-print`
- `station_icao`: `RKPK`
- `market_date`: `2026-08-17`
- `weather_regime`: marine/late reheat after apparent afternoon plateau
- `information_trigger`: early broad jump basket; late settlement-station print
- `failure_layer`: selector and exit, not data capture
- `failure_mode`: exact winner captured only inside a broad overlapping basket;
  main Cycle6 absent; no TP lifecycle on the successful branch
- `opportunity_status`: captured and executable, open mark only
- `weather_edge`: partial
- `timing_edge`: yes in broad observer, no in main Cycle6
- `execution_edge`: yes
- `evidence_grade`: partial pending official
- `repair_hypothesis`: use this only as a forward test of causal distribution
  over +1/+2 steps and lifecycle handoff; unified lifecycle must preserve a
  proven TP on the earlier token before any bounded reached-bucket upgrade,
  never as permission to buy every tail
- `repair_test_status`: ambiguous

Closest mechanisms:

- `busan-2026-08-11-price-only-dislocation-31c`: opposite timing result — the
  price moved before the retained print and the system missed the winner.
- `all-cities-c-2026-08-15-causal-book-psf-sweep`: recurring exact-winner
  selector problem; only 1 exact official-winning Cycle4 group among 38.
- `all-cities-c-2026-08-16-market-api-cycle6-psf-monitor`: broad observers
  occasionally captured an exact leader while strict Cycle6 did not.

Within the comparable stored RKPK market-led cases, this is the first clear
positive counterexample: `1 early captured / 2 reviewed price-or-print-led RKPK
cases` (17 Aug captured; 11 Aug missed). The denominator is small and does not
prove a strategy.

## Проверка прежнего исправления

- Atomic execution and minimum-order evidence worked: **supported**.
- The new unified execution arithmetic is consistent with the retained receipt,
  but it was deployed after the early entry and cannot claim causal credit.
- Cycle6 deterministic transition/rotation repair is **ambiguous/weakened** for
  coverage: it made no Busan entry, while an older broad cohort held the leader.
- Settlement-authority guard worked and must remain: the late 26°C print was
  not back-propagated into an earlier decision.

## Следующий честный тест

Do not change thresholds from this case. In the existing forward-only layer,
measure for at least 20 independent station-days:

1. distribution over the next +1/+2/+3 settlement prints at each causal jump;
2. exact-winner capture versus capital spent on overlapping losing branches;
3. TP25/50/90 and HOLD separately, with real bid depth and fees;
4. result without the largest winner and winner concentration;
5. official settlement separately from realized TP and open mark.

Success requires positive deduplicated after-cost performance both overall and
without the largest winner. Stop/rollback the hypothesis if broad baskets earn
only through one concentrated winner or increase losing capital faster than
exact-bucket capture.

## Статус

`partial: YES25 and YES26 entries captured / YES25 exit unproven / YES26 open
mark proven / official pending`.
