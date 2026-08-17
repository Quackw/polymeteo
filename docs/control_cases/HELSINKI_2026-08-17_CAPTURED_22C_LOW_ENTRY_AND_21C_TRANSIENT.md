# Хельсинки 17 августа 2026 — правильный 22°C пойман снизу, 21°C оказался transient

## 1. Что проверяем

**Claim:** Polymeteo причинно купил YES 22°C ниже 10¢ до вертикального роста и имел исполнимый выход выше 90¢.

**Вердикт: PROVEN.** Первый paper entry открыт по средней цене `8.183306¢`; до времени скриншота сохранён bid `97¢` с достаточной глубиной для всего lot. Это доказывает захваченный исполнимый ход. Официальный settlement и realized TP ещё не доказаны.

## 2. Доказательства

- Full-market screenshot: 22°C displayed99%, 23°C1.8%; SHA256 `f265a9b...`. `Observed / high`.
- YES21 screenshot: диапазон примерно35–70%, поздний spike около90%, затем падение ниже1%; SHA256 `2888f759...`. График не является fill. `Observed / high`.
- Server68 `station_max_jump_forward_cohort_v1/state.json`: на скачке EFHK18→20 создан `PAPER_ENTRY` YES22 по avg8.183306¢, 12.22 shares, fee `$0.04591`, total cost `$1.04591`. `Corroborated / high`.
- Retained books: в `12:20:32Z`, до файлового времени скриншота, YES22 bid97¢, bid-depth `$425.7905`. Lot12.22 shares полностью исполним. `Corroborated / high`.
- Frozen paper engine arithmetic: выход по97¢ даёт after-cost executable mark `+$10.7897099` для первого lot. Это mark/counterfactual exit, не realized TP. `Derived / high`.
- Official closeout EFHK17: `NO_EVIDENCE`, причина `station_day_registered_closeout_not_due`. `Corroborated / high`.

## 3. Что происходило

| UTC / Helsinki | Что было известно | Рынок и действие | Класс |
|---|---|---|---|
| 08:59–09:01 / 11:59–12:01 | EFHK high-water перескочил18→20 | YES22 bid7/ask8¢, avg `$1` 8.183306¢; **paper entry** 12.22 shares | corroborated |
| 09:05–11:15 / 12:05–14:15 | 22 ещё не достигнут | YES22 оставался исполним примерно3–14¢ | corroborated |
| 11:19–11:21 / 14:19–14:21 | max20→21 | второй YES22 lot по avg16.452781¢; YES21 был уже дорогим92¢ и не прошёл старый `$1` minimum | corroborated |
| 11:40–11:50 / 14:40–14:50 | рынок начал rotation | YES22 bid23→29→97¢ | corroborated |
| 11:59–12:01 / 14:59–15:01 | max21→22 | YES22 bid91¢; точный reached bucket подтверждён | corroborated |
| 12:20 / 15:20 | итог дня ещё не финализирован | YES22 bid97¢, весь первый lot исполним | corroborated |
| 12:22 / 15:22 | screenshots | UI показывает22=99%, 21<1% | observed |

Будущий официальный итог не используется в раннем entry.

## 4. Альтернативные объяснения

1. **Рынок запоздало отреагировал на ускорение и последующее достижение 22°C.** Лучше всего согласуется с причинными EFHK jumps и последовательностью books.
2. **Поздний jump был market rotation после нового station print, а не прогнозный edge.** Вероятно для финального движения; ранний entry всё равно существовал за три часа до него.
3. **UI99 мог быть тонким графиком.** Против: timestamped bid97¢ имел `$425.79` общей bid-depth, намного больше нашего lot.

## 5. Три преимущества

| Edge | Статус | Доказательство | Ограничение |
|---|---|---|---|
| Weather | yes, provisional | 18→20 jump выбрал +2 basket22, который позже достигнут | official final pending |
| Timing | yes | entry8.18¢ примерно за2ч49м до bid97¢ | exact provider publication lag separately pending |
| Execution | yes | actual paper fill, min5 passed; later bid depth covers12.22 shares | TP receipt not written |

## 6. Что взяли и упустили

- **YES22 первый lot:** captured and executable; actual paper entry `$1.04591`; executable pre-screenshot mark `+$10.78971`.
- **YES22 второй lot:** отдельный entry по16.45¢; не складываем с первым при оценке одной возможности без отдельного capital accounting.
- **YES21:** transient graph, но у station-trigger snapshots цена была68–92¢ и `$1` не проходил minimum5. Низкого причинного entry из предоставленных доказательств нет.
- **YES23 и NO22:** overlapping экспериментальные ветки; не складываются с YES22.
- Realized paper TP: отсутствует.
- Official settlement: pending.

## 7. Связь с прошлыми случаями

Fingerprint:

- `case_id`: `helsinki-2026-08-17-captured-22c-low-entry-and-21c-transient`
- `station_icao`: `EFHK`
- `market_date`: `2026-08-17`
- `weather_regime`: rapid multi-degree heating then market rotation
- `information_trigger`: station high-water step skip18→20
- `failure_layer`: exit lifecycle / strategy routing
- `failure_mode`: successful broad +2 paper entry was not attached to common TP lifecycle or promoted into Cycle6
- `opportunity_status`: captured and executable
- `weather_edge`: yes provisional
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for movement; official pending
- `repair_hypothesis`: route every accepted broad jump PAPER_ENTRY through the shared opportunity lifecycle while preserving strategy/economic identity
- `repair_test_status`: forward_pending

Closest cases: Busan17 (broad +2 captured correct leader early), Beijing17 (step-skip +2 missed by strict selector), Hong Kong17 (correct reached bucket missed by source adapter). In the narrow Aug17 reviewed step-skip cohort, broad jump captured the later displayed leader in Helsinki and Busan (`2/4`); Beijing and Hong Kong were missed (`2/4`). Helsinki is the strongest positive counterexample to the claim that +2 jumps are merely lottery tails.

## 8. Проверка прежнего исправления

- Broad atomic jump capture: **supported** — correct token, exact book, executable fill and later executable bid.
- Fixed `$1` minimum: not a blocker for YES22; it correctly blocked expensive YES21 at trigger time.
- Cycle6 exact-next selector: **weakened for coverage** — it did not own the successful +2 branch.
- Shared TP lifecycle: **failed/absent for this entry** — no realized TP receipt despite retained qualifying bids.
- Settlement safeguard: remains correct; no official HOLD claim before closeout.

## 9. Следующий честный тест

Не менять формулу выбора корзины по одному winner. Для следующих минимум20 accepted broad-jump paper entries:

1. передавать exact entry receipt в единый lifecycle;
2. вести TP25/50/90/HOLD как альтернативы одного lot;
3. сохранять bid-depth, fee и realized receipt;
4. дедуплицировать station/date/token между broad jump, Cycle6 и lag;
5. успех: 100% lifecycle attachment, ноль identity violations, положительный after-cost TP результат и без крупнейшего winner;
6. rollback: любой дубликат капитала или смешение official settlement с transient TP.

## 10. Статус

`confirmed captured movement / actual paper entry / executable +10.78971 mark / realized TP absent / official pending / no live change`.
