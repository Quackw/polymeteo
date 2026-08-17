# Токио / RJTT — 15 августа 2026: пропущенный YES29 и прибыльный TP на проигравшем YES30

## Что проверяем

**Claim under test:** строгий forward decision path Polymeteo открыл причинный,
минимально исполнимый `YES 29°C` дешевле 20¢ до его переоценки.

**Вердикт: CONTRADICTED для строгого входа; PROVEN для существования
исполняемой возможности; PROVEN для official weather-source closeout 29°C.**
Широкий station-jump observer сохранил paper receipt `YES29` по средней
`16.190476¢`, но строгий lifecycle отклонил его из-за `UNCERTAIN` heating.
Позже reached receiver увидел settlement-authorized 29°C по ask10¢, однако
также остался `NO_EVIDENCE`: operational-контур ещё показывал максимум28°C и
source-authority ошибочно стал `BROKEN`. Cycle 4 купил 31°C и30°C, но не29°C.

Точный Polymarket token settlement в локальном cache ещё не сохранён.
Отдельный официальный weather-closeout по объявленной WU station/date/unit
identity финализирован на29°C; UI показывает29°C как99.9–100%.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Full-market screenshot | UI показывает29°C 99.9% и поздний рост к100% | observed / high для UI, не token settlement |
| YES30 screenshot | 30°C торговалась примерно20–50%, затем обнулилась | observed / high для формы, не fill |
| Timestamped ladder books | последовательные книги29/30/31, $1 VWAP, minimum order и движение29 к99.9¢ | corroborated / high |
| `station_max_jump_forward_cohort_v1/state.json` | raw shadow PAPER_ENTRY29 по16.190476¢, 6.17647 shares, fee и causal jump28 | corroborated / high |
| `station_jump_transition_lifecycle_v1/state.json` | тот же receipt отклонён строгим lifecycle: timing context not proven | corroborated / high |
| `weather_architecture_repair_shadow_v1` | reached29 ask10¢, P29=20.690706%, expected hold +$1.02407, но source conflict 29 vs28 | corroborated / high |
| `weather_reprice_strategy_lab_v1/state.json` | Cycle4 positions30/31, TP receipts и HOLD marks | corroborated / high |
| `official_weather_closeouts/latest.json` | WU observation contract finalized29°C; daily summary30°C retained as disagreement | corroborated / high, explicit conflict preserved |

Screenshot hashes:

- full29: `0c0e861408e3e1ac0f4ec68032cc10a5e2897dd734518ae983390feb5030aa46`;
- YES30: `5e7e72d96241d61db13661a41a1d68f217a3cbe1209f3670a55633c003f9283b`.

## Что происходило

Tokyo uses `Asia/Tokyo = UTC+9`.

| UTC / Tokyo | Что было известно тогда | Рынок / действие | Статус |
|---|---|---|---|
| 14 Aug 18:20:53 / 15 Aug 03:20:53 | ранняя surface favoured upper tail | Cycle4 YES31 entry17¢, 5.88235 shares, total $1.0415 | actual paper entry |
| 15 Aug 00:10:42 / 09:10:42 | operational/settlement max27; authority не готова | YES29 avg19.047619¢, 5.25 shares, min5 пройден | executable, weather authority NO_EVIDENCE |
| 00:14:06 / 09:14:06 | jump27→28; exact-next29 | broad jump observer: YES29 avg16.190476¢, 6.17647 shares, total $1.0419 | raw PAPER_ENTRY; strict lifecycle later REJECTED because timing `UNCERTAIN` |
| 01:00 / 10:00 | WU station observation records29°C | рынок ещё не переоценён полностью | observed time; collector receipt later |
| 01:10:08–01:10:40 / 10:10 | settlement max29 PROVEN, operational max28; P29=20.690706% | YES29 bid/ask9/10¢, 10 shares, fee4.5¢, expected hold +$1.02407 | reached receipt executable, overall blocked by source conflict |
| 01:25:39 / 10:25:39 | operational max29 appears | YES29 still bid/ask15/19¢, 5.2273 shares | executable but authority snapshot again NO_EVIDENCE |
| 02:00:45 / 11:00:45 | max29 retained | YES29 bid/ask53/55¢; $1 no longer meets min5 | repricing underway |
| 02:40:45 / 11:40:45 | max29 already known | Cycle4 buys YES30 by13¢, 7.6923 shares, total $1.0435 | separate transient TP trade, not winner capture |
| 02:51–03:15 / 11:51–12:15 | 30 temporarily rises | YES30 TP25 +$0.35885; TP50 +$0.78121; TP90 +$1.49827 | alternative realized paper policies |
| 04:40 / 13:40 | max remains29 | YES29 first bid≥91¢ | too late for min-order $1 entry |
| 05:10–05:45 / 14:10–14:45 | temperature falling | YES29 bid96→99¢ | sustained, not one isolated trade |
| 09:15 / 18:15 | screenshots captured | UI29=99.9/100%, 30<1% | observed UI |
| 15:07 / 16 Aug 00:07 | WU daily station observations finalized | official weather-source max29°C | PROVEN; exact Polymarket token payout cache pending |

## Альтернативные объяснения

1. **Рынок переоценил достигнутые29°C после нового station observation.** Это
   лучше всего поддерживается WU observed time01:00Z и последовательными bids
   9→53→91→99¢.
2. **Один тонкий trade нарисовал вертикальную палку.** Это ослаблено серией
   timestamped books и реальным ранним $1 fill; позднее $1 уже не выполнял
   min5, поэтому палка не равна позднему входу.
3. **Реальный contract winner мог быть30°C из daily-summary.** WU summary
   действительно показывал30°C, но station observation rows показывают29°C,
   project closeout freeze выбрал declared observation contract, а UI рынка
   подтвердил29. Конфликт сохранён и не переписан молча; token settlement cache
   всё ещё нужен для окончательной payout-проверки.
4. **Strict no-entry был разумной осторожностью из-за uncertain heating.** Для
   pre-reached 00:14 это правдоподобно. Для 01:10 reached29 уже не требовал
   угадывать следующий градус; блок пришёл от false source conflict, поэтому
   объяснение не покрывает второе окно.

## Три преимущества

| Edge | Есть? | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | **yes for reached29** | settlement observation29 existed and official weather closeout later froze29 | probability surface still preferred30; WU summary conflict retained |
| Timing | **yes in collection, missed in strict action** | receipt29 ask10¢ existed about50m before bid53¢ | lower operational max converted clean higher settlement high into BROKEN conflict |
| Execution | **yes** | bid/ask9/10¢, 10 shares on $1, min5, fee, expected hold receipt; earlier16.19¢ receipt also passed | no real order; canonical strict paper position absent |

## Что взяли и упустили

### Правильная 29°C

- Broad station-jump observer записал `PAPER_ENTRY` по16.190476¢, но
  `decision_influence=false`; strict lifecycle rejected it. Это не Cycle5 и не
  каноническая paper-прибыль.
- Reached receiver позже имел ещё более сильный causal receipt: ask10¢,
  10 shares, total cost `$1.045`. При weather-closeout29 bounded HOLD
  counterfactual равен `+$8.955`; его нельзя записывать как фактический PnL.
- Cycle5 v1/v2 активировались после дешёвого окна и не имеют Tokyo opportunity,
  поэтому этот кейс их честно не тестирует.

### Cycle4 YES30 и YES31

Две entry-группы — один station-day capital `$2.085`; policy lanes внутри
каждого token альтернативны.

- YES30 по13¢: TP25 `+$0.35885`, TP50 `+$0.78121`, TP90 `+$1.49827`.
  SPLIT вернул net `$1.34614` против cost `$1.0435` и уже сохранил cash surplus
  около `+$0.30264`; HOLD29-style удержание ошибочной30 даёт около `-$1.0435`
  при official weather winner29.
- YES31 по17¢: TP25 `+$0.43132`, TP50 `+$0.59519`; SPLIT после обнуления
  остаётся около `-$0.305`, HOLD около `-$1.0415`.
- Нельзя складывать TP25+TP50+TP90 как общую прибыль. Корректное сравнение —
  выбрать одну exit policy на каждый token, затем netting двух tokens на
  station-day.

Итог решения важнее результата: upper30/31 были неправильны для settlement,
но 30 дал реальную transient TP-прибыль. Поэтому этот случай одновременно
поддерживает ранние TP как защиту и показывает, что basket selector пропустил
главную крупную позицию29.

## Связь с прошлыми случаями

Comparable cohort — три подробно разобранных Tokyo days: Aug12, Aug14, Aug15.

- adjacent/upper exposure присутствует `3/3`;
- exact displayed/official winner был фактически взят строгой strategy-lab
  линией в `2/3` (Aug12 YES29, Aug14 YES31; Aug15 YES29 missed);
- на Aug14 runner был нужен, чтобы сохранить правильный большой winner;
  на Aug15 TP был нужен, чтобы монетизировать неправильный transient30.

Отдельный текущий cohort `settlement high > lower operational high + executable
exact basket` состоит из Wellington15 и Tokyo15: блокировка произошла `2/2`.
Tokyo уже имеет official weather winner29; Wellington official pending. Это
повторяющийся архитектурный false-conflict, но не разрешение отключать source
identity/date/unit/generation safeguards.

## Learning fingerprint

- `case_id`: `tokyo-2026-08-15-missed-29c-source-lag-transient-30c-tp`
- `station_icao`: `RJTT`
- `market_date`: `2026-08-15`
- `claim_under_test`: strict forward path opened executable YES29 below20¢
- `weather_regime`: morning heating to29 followed by cooling/plateau
- `information_trigger`: WU settlement max29 first receipt plus operational lag28
- `failure_layer`: source-authority gating and basket selection
- `failure_mode`: authoritative higher high was invalidated by lower lagging operational max; upper30/31 received actual entries
- `opportunity_status`: seen in shadow, rejected by strict logic, executable
- `weather_edge`: yes for reached29
- `timing_edge`: yes in collector, missed in decision path
- `execution_edge`: yes paper counterfactual
- `evidence_grade`: confirmed books and weather closeout; market token payout pending
- `repair_hypothesis`: classify lower-fast-than-settlement as lag diagnostic when exact identity/unit/date/generation match; preserve quarantine for higher-fast, identity and revision conflicts
- `repair_test_status`: recurrent 2/2 current comparable cases; forward repair not tested

## Проверка прежнего исправления

- `REACHED_BUCKET_RECEIVER` selected exactly29 and preserved a complete
  profitable receipt: basket-selection repair is **supported at observation
  level**.
- Source-authority gating then overruled it: lower-fast conflict handling is
  **weakened / repair required in a new boundary**, not silently relaxed.
- Cycle4 TP policies are **supported for transient30**; HOLD is contradicted
  for that token. This does not choose a universal TP policy.
- Cycle5 v1/v2: **not fairly testable**, because activation followed the event.
- Station/date/unit/generation identity and settlement-source authority remain
  mandatory.

## Следующий честный тест

1. New forward-only source-lag classification: when settlement high is higher
   than operational max and exact identity/unit/date/generation match, retain
   settlement authority and mark the fast source as lagging diagnostic.
2. Do not symmetrically trust a higher fast max; it still requires settlement
   receipt or explicit separate quarantine.
3. Compare reached YES, exact-next YES and disciplined no-trade with causal
   books, minimum order and fees.
4. Report official HOLD, realized TP and open mark separately; net tokens by
   station-day and show result without largest winner.
5. Acceptance: independent forward closes improve exact-basket coverage and
   after-cost station-day PnL without admitting identity/source reversals.
   Stop if any mismatched station/date/unit/generation receives authority.

## Статус

`confirmed missed strict entry / confirmed executable receipt / official
weather-source winner29 / Polymarket token payout pending / Cycle5 not tested`.

Live, orders, risk and Telegram were unchanged.
