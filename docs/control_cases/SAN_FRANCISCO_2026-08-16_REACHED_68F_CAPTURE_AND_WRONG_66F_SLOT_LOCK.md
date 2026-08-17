# Сан-Франциско / KSFO — 2026-08-16, reached 68–69°F пойман, lifecycle зафиксирован на 66–67°F

## Что проверяем

**Claim:** Polymeteo имел причинный исполнимый paper-вход в официально
выигравшую корзину 68–69°F до финального рыночного скачка.

**Вердикт: PROVEN для broad station-jump paper receipt.** Самый чистый receipt
появился после того, как KSFO достиг 68°F: `2026-08-16T19:34:51Z`, YES68–69
по полному `$1 VWAP 16¢`, 6.25 shares, total cost `$1.042`. Официальный
финализированный максимум KSFO — 69°F, следовательно этот token выиграл.

Это **не победа canonical transition lifecycle**: он раньше занял единственный
station/date слот YES66–67 по 4¢ и официально закрыл его в `-$1.048`.

## Доказательства

- Скрин `codex-clipboard-c8f16522-e333-4fc5-a7cc-59a3247312a5.png`, capture
  mtime `2026-08-17T13:52:30Z`, SHA-256
  `6d70200d552df7fa72327a3377f37d987acd3e70cbf01bed1d358d9e697a7ec4`:
  ended market, 68–69°F — 100%; 65°F or below, 66–67°F, 70–71°F — 1%.
- `server68:outputs/official_weather_closeouts/latest.json`: `PROVEN`, KSFO,
  2026-08-16, finalized max 69°F, station/date aligned, Weather Underground
  daily history, collected `2026-08-17T07:07:35Z`.
- `station_max_jump_forward_cohort_v1/state.json`: reached/current YES68 receipt
  after max reached 68°F, bid/ask `13/16¢`, average ask `16¢`, ask depth
  `$1411.81`, bid depth `$12.03`, minimum 5 shares met, paper entry `$1`.
- Broad observer contains six overlapping YES68 receipts at 16–20¢ from
  different station jumps. They are one economic risk and must not be summed.
- `station_jump_transition_lifecycle_v1/state.json`: canonical position YES66
  entry 4¢, 25 shares, official payout zero, PnL `-$1.048`. Later YES68
  evaluations were rejected by `one_transition_position_per_station_date` or
  by a later heating/minimum-order state.

## Что происходило

| UTC / KSFO local | Что было известно тогда | Действие |
|---|---|---|
| 13:31 / 06:31 | Ранний max 59°F; 68–69 ещё далеко | Broad +2 observer уже купил YES68 по 18¢; это верхний tail, не чистое weather-edge доказательство |
| 18:21 / 11:21 | Max 65°F, heating-limited | Broad observer купил YES68 по 20¢ |
| ранее в lifecycle | Ранняя reached/transition логика выбрала YES66 по 4¢ | Единственный station/date slot занят до появления winner evidence |
| 19:24 / 12:24 | Max 67°F; 68–69 следующая корзина; cooling started | Broad +1 receipt YES68 по 16¢, исполнимо |
| 19:34 / 12:34 | KSFO уже достиг 68°F; source/context proven | Broad current/reached YES68 по 16¢; самый сильный причинный вход |
| позднее | Рынок переключился с 70–71 на 68–69 | Скрин показывает 68–69 на 100% |
| 07:07 следующего дня | Official KSFO max finalized 69°F | YES68–69 winner; canonical YES66 loser |

## Альтернативные объяснения

1. **Рынок поздно признал уже достигнутую 68–69°F корзину — наиболее вероятно.**
   Reached receipt предшествует финальному dominance и связан с exact KSFO.
2. **Случайная ранняя upper-tail ставка — верно для первых receipts, но не для
   reached68 receipt.** Поэтому ранние шесть входов не считаются шестью edges.
3. **Тонкая книга/одна сделка — не поддержано:** `$1` полностью исполнен, ask
   depth >$1400, official outcome совпал.
4. **°F bucket или station mismatch — исключено:** native F, exact KSFO,
   finalized 69°F входит в 68–69°F.

## Три преимущества

- **Weather edge: PROVEN только для reached68 receipt.** Факт 68°F уже был
  station-authorized; ранние +2 receipts не доказывают такую же точность.
- **Timing edge: PARTIAL.** Receipt причинный и до финального dominance, но точное
  первое market rotation time из одного скрина не восстановлено.
- **Execution edge: PROVEN.** VWAP, spread, depth, fee, shares и minimum order есть.

## Что взяли и упустили

- Broad paper observer фактически взял winner; reached receipt 16¢ дал бы
  официальный payout `$6.25` при cost `$1.042`, то есть **derived +$5.208**.
- Это derived settlement результата реального paper receipt, но broad state не
  присоединил closeout и не записал его как canonical realized PnL.
- Canonical lifecycle взял YES66 и официально потерял `$1.048`.
- Шесть overlapping YES68 receipts не складываются: station/date/token один.
- Графическое движение 70–71 → 68–69 не доказывает цену каждого промежуточного
  момента; для входа используется только timestamped book.

## Связь с прошлыми случаями

- Сан-Франциско 11-Aug: центральный winner был виден, но оставался
  counterfactual; здесь reached winner имеет настоящий paper receipt.
- Джидда 17-Aug: lifecycle потерял ранний winner receipt из-за позднего rejected
  receipt. Здесь другой вариант того же архитектурного семейства: ранний wrong
  token занял единственный слот и заблокировал upgrade к reached winner.
- В двух вручную разобранных сегодня lifecycle-gap кейсах (`2/2`: Jeddah,
  San Francisco) broad observation нашёл winner, но canonical lifecycle не
  превратил его в корректный итоговый PnL. Механизмы различны и чинятся отдельно.

## Проверка прежнего исправления

Adaptive minimum repair здесь не нужен: reached YES68 по 16¢ полностью выполнял
minimum order. `earliest accepted receipt preservation` из Джидды тоже не решает
wrong-token slot lock. Нужна отдельная frozen гипотеза:

`AUTHORIZED_REACHED_BUCKET_POSITION_UPGRADE_V1` — canonical lifecycle может
заменить ранний недостигнутый token только когда settlement-authorized running
max уже вошёл в другой exact bucket, новая книга полностью исполнима, identity
чиста, а старую и новую позицию учитывают как один экономический риск.

Статус гипотезы: `not_tested`; production thresholds не менялись.

## Следующий честный тест

- Replay на уже закрытых cases только для проектирования state transition, не
  для доказательства прибыли.
- Новая activation boundary и forward-only shadow cohort.
- Метрики: official PnL пары `keep-first` против `upgrade-on-authorized-reached`,
  капитал, число upgrades, результат без крупнейшего winner.
- Stop condition: upgrade ухудшает official PnL или ослабляет station/date/token
  authority, minimum size либо economic dedup.

## Learning fingerprint

- `case_id`: `san-francisco-2026-08-16-reached-68f-capture-wrong-66f-slot-lock`
- `station_icao`: `KSFO`
- `market_date`: `2026-08-16`
- `weather_regime`: marine / heating-limited then cooling-started
- `information_trigger`: settlement-authorized running max reached 68°F
- `failure_layer`: lifecycle / position selection
- `failure_mode`: early wrong-token one-slot lock blocks reached winner upgrade
- `opportunity_status`: broad captured and executable; canonical lifecycle missed
- `weather_edge`: yes for reached receipt
- `timing_edge`: partial
- `execution_edge`: yes
- `evidence_grade`: confirmed, official finalized
- `repair_hypothesis`: authorized reached-bucket position upgrade
- `repair_test_status`: not_tested

## Статус

**PROVEN broad winner entry / PROVEN official winner / canonical strategy LOSS /
new lifecycle repair hypothesis NOT TESTED.**

Live trading, orders, risk и Telegram не менялись.
