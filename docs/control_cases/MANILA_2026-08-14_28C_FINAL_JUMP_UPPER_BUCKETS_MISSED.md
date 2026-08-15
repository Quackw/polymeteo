# Манила / RPLL — 2026-08-14, ранний YES28 пропущен, поздний reached уже дорог

## Что проверяем

**Утверждение:** после activation boundary cycle4 у Polymeteo существовал
причинный minimum-order-compliant YES28 book, где сохранённая P(28) была выше
`$1` VWAP, но стратегия не сформировала YES28 candidate.

**Вердикт: PROVEN.** В `2026-08-13T22:05:45Z` (06:05 Manila) архив сохранил
P(28)=`17.4298%`, `$1` VWAP=`4.827586¢`, 20.714 shares и min size5. В 339
RPLL/date evaluations нет ни одного YES28 candidate; два bucket28 candidates
были только NO и оба отвергнуты. Фактические unique YES entries ушли в
30/31/33°C.

Это не доказывает official profit: market UI показывает 28°C 100%, но official
closeout ещё `NO_EVIDENCE`. Отдельный более узкий claim о reached-entry после
первого физического28 **CONTRADICTED для frozen `$1` execution**: первая
сохранённая fast/aviation high28 пришла при ask79¢ и только1.27 shares на `$1`.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Full-market screenshot, capture `2026-08-14T11:50:26Z`, SHA256 `178466b558451f70eb62edeb7c1d1314e5f78b53d0e5a224a2302b3cd1b00890` | 28°C displayed100%; 29/30/31 ниже1%; поздний ступенчатый jump28 | Observed / high для UI, не settlement |
| YES27 screenshot, capture `2026-08-14T11:50:41Z`, SHA256 `416e4834c099d5a1b0b6b9cfef9d3dd14be55114e8e5d3da4f85ebc0f1a34c09` | 27°C displayed ниже1%; ранее линия поднималась примерно до80% | Observed / high для формы, не fill |
| Server68 ladder books, 285 early и143 same-day rows на bucket | exact RPLL/date/C identity, probabilities, bid/ask, `$1` VWAP и min size | Corroborated / high |
| Reprice evaluation archive, 339 RPLL/date evaluations | YES28 candidate отсутствует; имеются только два rejected NO28 candidates | Corroborated / high |
| Reprice state | Unique actual entries YES33, YES30, YES31; fee, shares и last proven marks | Corroborated / high |
| Source-authority / architecture observers | late aviation max28, operational27, settlement max27, authority `NO_EVIDENCE`; receiver blocks | Corroborated / high |
| Official closeout passport | RPLL/2026-08-14 `NO_EVIDENCE` | Corroborated / high |

Файловые времена скринов соответствуют 19:50:26 и19:50:41 в
`Asia/Manila`. Часовой пояс графика и cursor-times неизвестны; точные часы
ниже взяты из книг, а не интерполированы по картинке.

## Что происходило

| UTC / Manila | Знаемо тогда | Рынок / действие | Класс |
|---|---|---|---|
| Aug13 07:30 / 15:30 | Ladder P28 `6.1054%`; early strategy использует отдельную run-matched surface | YES28 `$1` VWAP3.980892¢, 25.12 shares; система вместо него открыла legacy YES33 по6¢ | Corroborated / high; surfaces conflict retained |
| Aug13 20:45 / Aug14 04:45 | P28 `17.4298%`, P30 ladder `27.7602%` | YES28 VWAP4.545455¢,22 shares; actual YES30 entry по19¢ | Corroborated / high |
| 22:01:58 / 06:01:58 | cycle4 activation boundary | Новая когорта начинается без ретроактивного изменения формулы | Corroborated / high |
| 22:05 / 06:05 | P28 `17.4298%`; exact fast/settlement authority ещё не GREEN | YES28 VWAP4.827586¢,20.714 shares; первый post-boundary book, входа/candidate нет | Corroborated / high |
| Aug14 00:00 / 08:00 | observed/operational/settlement max27 | YES28 bid/ask14/16¢,6.25 shares; ещё исполним | Corroborated / high |
| 03:05 / 11:05 | max27; P31 strategy `39.850462%` | cycle4 YES31 по VWAP5.645161¢,17.714 shares | Corroborated / high |
| 05:00 / 13:00 | max27; market временно уверен в27 | YES27 bid/ask74.4/74.9¢; YES28 `$1` VWAP15.172414¢,6.59 shares | Corroborated / high |
| 06:00 / 14:00 | max27, `past_peak` | YES27 18.6/54¢; YES28 34/41¢, `$1` only2.44 shares | Corroborated / high |
| 06:20 / 14:20 | settlement still max27 | YES28 bid/ask56/67¢; `$1` only1.49 shares | Corroborated / high |
| 07:05 / 15:05 | operational/settlement still27 | YES28 80/82¢; market already repriced before our high28 evidence | Corroborated / high |
| 07:25 / 15:25 | first archived `observed_max_c=28`; operational27, authority not GREEN | YES28 75/79¢, `$1` 1.266 shares, min5 failed | Corroborated / high |
| 08:05 / 16:05 | observed28 but no settlement authority | YES28 bid/ask95/98¢ | Corroborated / high |
| 08:25 / 16:25 | fast observed max falls back28→27; authority remains `NO_EVIDENCE` | YES28 already98/99¢ | Corroborated conflict / high |
| 11:50 / 19:50 | screenshots | 28 displayed100%, 27 below1% | Observed; official pending |

## Что увидела система и почему не вошла

Система видела exact YES28 books и даже сохраняла положительный model/price
gap после boundary. Но candidate layer не выбрал YES28: 339 evaluations не
содержат ни одного YES28 candidate. Это **missed by signal selection/eligibility**,
а не observer outage и не отсутствие ликвидности раннего окна.

Причина ещё не сведена к одному флагу. Доказано, что actual selectors выбрали
верхние buckets, а YES28 оставался только контекстной ценой. На поздних
evaluations появились `settlement_authorized_max_missing`,
`source_authority_not_green:NO_EVIDENCE` и `source_authority_positive_entry_not_allowed`.
Нельзя задним числом утверждать, что только один из этих blockers объясняет
первое post-boundary окно.

Reached receiver, напротив, не должен был покупать поздно: при первом high28
ask79¢, after-cost edge по сохранённой P28 отсутствовал и `$1` не выполнял
minimum5 shares. Здесь safeguard от поздней погони сработал правильно.

## Фактические paper-позиции

Три unique entry groups относятся к одному station-day; TP25/50/90/SPLIT/HOLD
внутри каждого token — policy mirrors и не суммируются.

| Bucket / family | Entry | Последний доказанный mark |
|---|---|---|
| YES33 / `EARLY_RUN_MATCHED` | Aug13 07:30, ask6¢,16.667 shares, total `$1.047` | `-$1.03116333` в04:55Z; позже mark `NO_EVIDENCE` |
| YES30 / `PERSISTENT_VALUE_TOP2` | Aug13 20:45, ask19¢,5.263 shares, total `$1.0405` | `-$1.03549684` в11:00Z |
| YES31 / `RUN_CONSENSUS_PERSISTENCE` | Aug14 03:05, VWAP5.645161¢,17.714 shares, total `$1.04718` | `-$1.03034571` в09:20Z |

Вложенный unique paper capital: `$3.13468`. Realized paper TP: `0` доказанных.
Открытые marks относятся к разным часам, поэтому не выдаются за один текущий
portfolio snapshot. Official settlement/PnL отсутствует. Крупнейшего winner в
фактических позициях нет: YES28 вообще не открыт.

## Альтернативные объяснения

1. **Рынок заранее ожидал28, затем получил собственное физическое
   подтверждение раньше Polymeteo.** Сильнейшее: bid28 вырос выше50¢ ещё до
   нашего first observed28.
2. **Fast/aviation source дал поздний и нестабильный high28, а settlement
   collector остался на27.** Поддержано 28→27 rollback и authority
   `NO_EVIDENCE`; объясняет поздний reached receiver, но не ранний selector gap.
3. **Один тонкий trade нарисовал переворот.** Ослаблено: 143 последовательных
   same-day books, исполнимые ранние `$1` fills и длительные bid changes27→28.
4. **UI ещё может измениться до official settlement.** Возможно; именно поэтому
   displayed100 не считается official win.

## Три преимущества

| Edge | Есть? | Доказательство | Failure point |
|---|---|---|---|
| Weather | partial | post-boundary ladder P2817.43% против VWAP4.83% | run-matched/strategy surface identity и official outcome ещё не закрыты |
| Timing | yes early; no reached | early window сохранён часами; high28 пришёл после repricing | candidate selection early, source latency late |
| Execution | yes early; no late under `$1` |20.7 shares early; only1.27 at first observed28 | minimum order after physical signal |

## Что взяли и упустили

- Early post-boundary YES28: **missed by logic/eligibility**, execution PROVEN,
  official result pending.
- Reached YES28 after high28: **seen too late and correctly filtered** under
  frozen `$1`/authority contract.
- YES27 reversal: **real market flip**, but это не наша позиция и не прибыль.
- YES30/31/33: **captured and executable adverse exposures**, без доказанных TP.
- Движение4.83→≈100¢ нельзя записывать как realized или official PnL: paper
  entry отсутствовал.

## Связь с прошлыми случаями

Fingerprint: `tropical unstable / exact lower bucket cheap and model-positive /
candidate selector stays upper / late physical receipt after reprice /
adjacent upper losses / official pending`.

Ближайший кейс —
`MANILA_2026-08-13_REACHED_28C_HEATING_GATE_CONFLICT.md`. В двух consecutive
reviewed Manila station-days displayed winner был28°C; фактическая YES28
позиция отсутствовала `2/2`, и верхние YES buckets присутствовали `2/2`.
Это повторяющийся upper-selection pattern.

Но reached execution различается: Aug13 post-hit YES28 оставался по5.3–7¢ и
проходил min size, Aug14 первый high28 пришёл при79¢ и min failed. Поэтому
дешёвый reached-window подтверждён только `1/2`, а не `2/2`.

## Проверка прежнего исправления

- `REACHED_BUCKET_RECEIVER v3`: **ambiguous/not fairly testable** — settlement
  authority28 отсутствовал, а к first physical evidence execution уже не
  проходил. Это не failure receiver.
- Settlement-authority safeguard: **supported; сохранить**.
- cycle4 early exact-value selection: **weakened** — первый post-boundary
  causal book был сильным, но YES28 candidate отсутствовал.
- Никакая формула внутри текущей cohort не меняется.

## Следующий честный тест

Отдельная frozen forward-only линия `CHEAP_EXACT_BUCKET_VALUE` должна на новых
station-days только логировать exact buckets, где model P существенно выше
fee-adjusted `$1` VWAP и min size выполнен, независимо от top-2 rank. Она не
может заменять reached receiver или обходить source quarantine.

Сравнение на20 независимых post-activation station-days:

1. actual selector против exact-value shadow;
2. market и limit paper execution отдельно;
3. station-day net PnL со всеми overlapping buckets;
4. official settlement, realized TP и open mark раздельно;
5. результат без крупнейшего winner, капитал и unmarkable positions.

Success: positive after-cost official PnL и лучшая winner coverage без роста
adverse station-day exposure. Stop: source identity conflict, ухудшение PnL без
largest winner или систематическое добавление дешёвых хвостов без TP/settlement
результата.

## Статус

`partial`: ранний selection miss и execution доказаны; late reached no-entry
обоснован; official settlement и прибыль новой гипотезы остаются
`NO_EVIDENCE`.
