# Шанхай / ZSPD — 2026-08-12, пойманный YES 27°C и ошибочный поздний YES 29°C

## Что проверяем

**Утверждение:** Polymeteo причинно и paper-исполнимо купил итоговую корзину
`YES 27°C` почти у дна, но позже снова открыл более горячий `YES 29°C` из-за
смещённой вверх probability surface и устаревшего peak-timing контекста.

**Вердикт: PROVEN для обоих paper-входов и сохранённых выходов/marks; PARTIAL
для официального результата.** Скрин показывает `27°C 96.2%`, но это цена UI,
а не официальный settlement. WU exact high-water и NOAA high-water равны
`27°C`, однако день ещё помечен provisional/open.

Главная находка — не отсутствие данных. При правильном входе система уже знала
max `27°C`, видела откат к `26°C` и свежий переход
`HEATING_LIMITED → COOLING_STARTED`. При позднем входе в `29°C` source был
свежим, но поле `timing_as_of_utc` оставалось от `00:49Z`, то есть было старше
решения на 5 часов 17 минут. Одновременно модель дала `32.30%` на 29°C и лишь
`1.60%` достигнутой 27°C. Это доказанный разрыв между свежей погодой, старым
timing state и некалиброванной поздней верхней вероятностью.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-e1530f54-61ff-4631-8873-db6f16e2e171.png`, SHA256 `ef10c941…` | UI в `08:01:05Z`: 27°C 96.2%, 28°C 4%, 29°C ниже 1%; поздний collapse верхних корзин | Observed / high для UI |
| `weather_reprice_strategy_lab_v1/state.json`, update `07:56:25Z` | Точные entry groups, книги, fees, $1/$10 fills, TP25/50/90, split и HOLD marks | Corroborated / high |
| `atomic_probability_passport/latest.json`, capture `08:00:57Z` | ZSPD max27/current26, WU/NOAA identity, дождь/облачность, model surface и same-generation books | Corroborated / high |
| `peak_timing_shadow_v2/state.json`, update `07:57:31Z` | AFTER_EXPECTED_WINDOW, `REHEATING_EXTENSION`, current26/max27 и рыночные sustained moves | Corroborated / high |
| `weather_reprice_selector_v2/state.json` | v2 activated `06:44:03Z`, ZSPD evaluations0 | Corroborated / high; v2 не кредитуется |

Файловое время скрина: `2026-08-12T11:01:05+03:00`, то есть `08:01:05Z` /
`16:01:05 Asia/Shanghai`. Точный timezone шкалы графика и cursor time неизвестны.

## Причинная временная линия

| UTC / Shanghai | Что было известно | Стакан | Действие | Класс |
|---|---|---|---|---|
| 11 Aug 16:00 / 12 Aug 00:00 | ZSPD уже печатает 27°C; это first high-water дня | Ранний рынок ещё не определён | Никакого jump не требуется: достигнутая корзина известна с полуночи | causal / confirmed |
| 20:39 / 04:39 | max27; forecast mean28.32; P27=12.70%; timing fresh | YES27 bid/ask `0.2/1.0¢`; $1 avg `1.071429¢`, 93.33 shares | Контекст меняется `HEATING_LIMITED → COOLING_STARTED` | causal / confirmed |
| 21:00 / 05:00 | max27 сохраняется, current source уже охлаждается | entry depth ask `$22,842.96`, min5; $1 fully filled | `PEAK_TRANSITION YES27` PAPER_ENTRY | causal paper / confirmed |
| 22:25 / 06:25 | Новый исполнимый bid | avg exit bid `2.010714¢` | TP25 и TP50 закрываются по `+$0.73525667` | paper / confirmed |
| 22:30 / 06:30 | Рост продолжается | avg exit bid `2.510714¢` | TP90 закрывается по `+$1.17965333` | paper / confirmed |
| 12 Aug 05:53 / 13:53 | fresh source max27; модель mean27.6575 | Рынок уже даёт 27/28 ask `35/63¢`, 29 ask около `4–6¢` | Weather input свежий | causal / confirmed |
| 06:05 / 14:05 | P29=`32.304469%`, P30=`34.584716%`, **timing_as_of всё ещё 00:49Z** | YES29 bid/ask `3/4¢`; $1 и $10 fully filled | `PERSISTENT_VALUE_TOP2 YES29` PAPER_ENTRY | causal paper / process defect |
| 07:30 / 15:30 | BKN, light rain showers, temp/dewpoint `26/26`, wind14kt; max27 | Верхние корзины рушатся | Физический режим не подтверждает +2°C reheat | causal / confirmed |
| 07:55–08:01 / 15:55–16:01 | current26/max27; official day open | YES27 avg exit bid `95.0577¢`; YES29 bid `0.1¢`; UI 27=96.2% | HOLD27 mark `+$87.45184`; YES29 mark `−$1.02425` | paper / official partial |

## Что реально взяли

- Уникальный winning exposure: `PEAK_TRANSITION YES 27°C`.
- $1 paper entry: average ask `1.071429¢`, 93.3333 shares, fee `$0.04946`,
  total cost `$1.04946`.
- TP25 и TP50 — не две независимые сделки: обе policy mirrors закрылись на
  одной первой подходящей книге с PnL `+$0.73525667`.
- TP90: `+$1.17965333` after all costs.
- HOLD: сохранённый executable mark `+$87.45183666`; это mark, не realized.
- Split 50/25/25: первые 75% реализовали net proceeds `$1.46154667`, остаток
  25% имел полный combined PnL `+$22.57963333` на последнем снимке.

### Масштаб $10

Стакан резко меняет картину. $10 entry был бы не по `1.07¢`, а по средней
`3.28261¢` из-за slippage; total cost `$10.48359`, 304.6356 shares. Поэтому
ранние TP25/TP90 книги дали бы **убыток** (`−$5.79880` / `−$7.69989`), тогда
как удержание до последней книги дало counterfactual mark `+$274.41783`.
Значит нельзя умножать $1 TP на десять: размер и выходная политика критичны.

## Что взяли неправильно

- `PERSISTENT_VALUE_TOP2 YES29` в 14:05 local по average ask `4¢`, total
  `$1.048`, 25 shares.
- Последний bid `0.1¢`, after-cost mark `−$1.02425`; ни один TP не сработал.
- $10 replay: entry avg `4.430385¢`, total `$10.47785`, последний mark
  `−$10.263406`.
- Это пять policy mirrors одной entry group, а не пять независимых убытков.

## Почему модель ошиблась

1. Probability surface после conditioning только обнулила корзины ниже уже
   достигнутых 27°C, но почти всю массу оставила выше: P27 1.60%, P29 32.30%,
   P30 34.58%.
2. Peak-timing не был same-time: решение 06:06Z использовало timing state
   00:49Z. Свежий source и старое состояние дня были склеены в один паспорт.
3. Не потребовалось нового causal heat proof для покупки `max + 2°C` после
   многих часов без нового high-water.
4. Поздняя физика была неблагоприятной: 26/26°C, broken cloud, light showers,
   ветер 14kt. Эти признаки находились в данных, но не ограничили верхний
   persistent-value entry.

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|
| 27°C был случайным дешёвым лотерейным билетом | Ask всего1¢ | max27 уже доказан; fresh cooling transition; позже executable bid95¢ | 3 |
| Рынок сам ошибался до позднего source update | Долгая волатильность 27/28/29 | 27 был в exact history с local midnight; система видела его до entry | 2 |
| Верхний промах вызван calibration bias + stale timing | P29/30 суммарно66.9%; timing age5h17; дождь/current26 | Нужен forward cohort, один кейс не задаёт универсальный порог | 1 |
| 29°C всё ещё мог быть разумным late reheat | phase формально EXPECTED_PEAK_WINDOW | timing phase stale; max27 не рос, physical layer adverse, 29 рухнул | 4 |

## Три преимущества

| Edge | 27°C | 29°C |
|---|---|---|
| Weather | **yes / official partial**: reached max27 и cooling | **no**: surface перевесила фактическую физику |
| Timing | **yes**: fresh transition before repricing | **no**: timing state старше решения на5h17 |
| Execution | **yes $1**; $10 зависит от exit | **yes технически**, но отрицательный signal edge |

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `shanghai-2026-08-12-peak-transition-27c-stale-upper-reentry`
- `station_icao`: `ZSPD`
- `market_date`: `2026-08-12`
- `claim_under_test`: reached27 captured; late upper29 adverse
- `weather_regime`: humid/rainy plateau at27 followed by cooling
- `information_trigger`: peak transition, then persistent top2
- `failure_layer`: timing fusion and probability calibration
- `failure_mode`: fresh source combined with stale timing and upper-biased surface
- `opportunity_status`: captured winner plus captured adverse re-entry
- `evidence_grade`: confirmed paper chain; official partial
- `repair_hypothesis`: `FRESH_TIMING_UPPER_REHEAT_GUARD_V1`
- `repair_test_status`: `forward_pending`

Ближайшие аналоги:

1. Tokyo 12 Aug: ранний modal winner пойман, но после reached max/cooling открыт
   проигрывающий hotter bucket. Shanghai усиливает повторяемость проблемы.
2. Helsinki 11 Aug: reached18, но surface оставалась смещена к19–20.
3. Seoul 11 Aug: calibration снизила правильную32 и позволила верхний33.
4. São Paulo 11 Aug — положительный контроль: reached18 + cooling купили именно
   достигнутую18, а не недоказанную hotter19.

В узком reviewed cohort `reached bucket + upper-biased surface + фактический
hotter paper entry` совпадение теперь **4/4 station-day**: RKSI, EFHK, RJTT,
ZSPD. Это исследовательская частота, а не доказанная прибыльность или готовый
production threshold.

## Проверка прежних исправлений

- Receipt-timed WU/NOAA high-water, identity, same-generation books, fees,
  min-size и $1/$10 replay сработали: evidence repair **supported**.
- TP25/50/90/SPLIT/HOLD writer сработал и показывает реальный trade-off:
  exit laboratory **supported**.
- Узкая техническая часть `FRESH_TIMING_UPPER_REHEAT_GUARD_V1` уже установлена:
  lab writer с SHA256 `703ef402…` получил жёсткий предел возраста timing
  `1200s` в `06:09:31Z`, то есть через 3m53s после ошибочного entry 29°C и до
  активации selector v2 в `06:44:03Z`. В естественных серверных циклах guard
  уже отклоняет строки с `timing_state_stale` / `timing_row_stale_at_atomic`.
  Поэтому точный дефект «fresh source + timing старше 5h» считается
  **installed and runtime-supported**, но сам проигрыш произошёл до установки.
- `PERSISTENT_VALUE_TOP2` поддержан Tokyo winner, но в Shanghai дал поздний
  верхний loser. Безусловно считать top2 прибыльной стратегией нельзя.
- Более широкая смысловая часть — для `max + 2°C` требовать свежий
  `HEATING_CONTINUES`/remaining-heat proof и учитывать BKN/rain/current below
  max — ещё не operationalized и остаётся `forward_pending`. Shanghai нельзя
  называть нарушением этой ещё не установленной части ремонта.
- Selector v2 запущен после обоих ключевых решений и не имеет ZSPD evaluations;
  ни winner, ни loser ему не приписываются.

## Следующий честный тест

Paper-only `FRESH_TIMING_UPPER_REHEAT_GUARD_V1`:

1. Для нового entry выше достигнутого high-water требовать peak-timing proof из
   текущего поколения/ограниченного writer cycle; stale timing блокирует entry.
2. Для `max + 2°C` после длительного plateau требовать свежий
   `HEATING_CONTINUES` и положительный remaining-heat proof; BKN/rain/current
   below max сохранять как отрицательные признаки.
3. Не блокировать reached-bucket `PEAK_TRANSITION` и ранний run-consensus — это
   отдельные гипотезы.
4. Набрать минимум 20 независимых station-day и сравнить official after-cost
   PnL с текущей политикой, отдельно $1 и $10 depth replay.
5. Rollback: guard пропускает доказанные late-reheat winners чаще, чем убирает
   confirmed upper losses.

По одному Shanghai formula/live thresholds не меняются.

## Статус

`PROVEN captured paper winner / PROVEN stale-timing upper loser / official pending / v2 not credited / stale-clock repair runtime-supported / upper-reheat semantic repair forward_pending`.
