# Циндао / ZSQD — 2026-08-12: пропущенный 32°C и двойной дешёвый YES33

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо купил `YES 32°C` до
вертикальной переоценки рынка.

**Вердикт: CONTRADICTED.** Позиции 32°C не было. Вместо неё лаборатория
создала пять уникальных входных групп: YES28 дважды, YES29 и YES33 дважды.
Особенно важен момент `14:05` местного времени: max32 уже был известен,
`P(32)=45.74%` была выше `P(33)=42.01%`, однако 32°C стоил 93¢, а дешёвый
33°C — около4.76¢ для $1 fill. `MODEL_REVISION` и
`PERSISTENT_VALUE_TOP2` одновременно купили один и тот же YES33 двумя
независимыми paper entry groups.

Скрин показывает 32°C по99.9%, а exact open-day high-water ZSQD равен32°C.
Но официальный closeout ещё не due, поэтому официальный winner пока
**UNPROVEN**.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-955ac5a4-d070-4cfb-84e1-70c3cf6650de.png`, SHA256 `04431056…` | 32°C отображается99.9%; ранее цена долго находилась приблизительно в диапазоне10–25%, затем росла ступенями | Observed / high; ранний fill не доказан |
| Метаданные PNG | Снимок `2026-08-12T10:46:20Z` / `18:46:20` Asia/Shanghai | Observed / high |
| Server68 WU intraday ZSQD | 32°C observation04:00Z, first seen04:30:06Z; identity/status PROVEN | Corroborated / high |
| Reprice lab state | 5 unique entry groups, 22 policy rows; позиции32 отсутствуют | Corroborated / high |
| Reprice evaluation06:05Z | max32; P32 45.743%, P33 42.012%; book32 90/93¢, book33 3/4¢; $1 avg33=4.755¢ | Corroborated / high |
| Peak timing в том же evaluation | timing as-of00:49:25Z при решении06:05Z; ошибочно `BEFORE_EXPECTED_WINDOW / HEATING_CONTINUES` | Corroborated / high |
| Airport event | high-water32 PROVEN, но embedded WU proof NO_EVIDENCE: receipt age15.18m | Corroborated / high |
| Official closeout | `station_day_registered_closeout_not_due` | Corroborated / high |

Главный пробел: точный стакан32 в `04:30Z`, когда exact receipt впервые стал
доступен, не попал в entry evaluation. Поэтому движение видно направленно, но
исполняемый ранний вход32 остаётся недоказанным.

## Что происходило

Станция `ZSQD`, Asia/Shanghai, native unit °C, правило nearest integer.

| UTC / Циндао | Информация на тот момент | Рынок / модель | Действие |
|---|---|---|---|
| Aug11 03:21Z / 11:21 | ранний прогноз, день ещё впереди | P28 8.68%, avg ask6.4¢ | EARLY_RUN_MATCHED покупает28 |
| 00:50Z / 08:50 | heating continues; operational update | P28 5.80%, avg1.76¢; P29 19.73%, avg5.56¢ | STATION_JUMP_LAG покупает28, HEATING_MOMENTUM покупает29 |
| 04:00Z / 12:00 | exact source печатает32 | exact receipt ещё не получен | Нельзя переносить знание назад |
| **04:30:06Z / 12:30:06** | collector впервые получает exact max32 | точный book32 в evaluation отсутствует | **receiver32 trigger/position отсутствует** |
| **06:05Z / 14:05** | fresh source max32, но timing age≈5ч16м | P32 45.74%, ask93¢; P33 42.01%, $1 avg4.755¢ | **две entry groups YES33** |
| 07:03Z / 15:03 | P32 всё ещё45.74% | avg ask32=99¢, min5 не проходит, EV отрицательный | поздний32 правильно отклонён |
| 07:41Z / 15:41 | timing наконец `AFTER_EXPECTED_WINDOW / COOLING_STARTED` | avg ask32≈99.7¢ | полезный вход уже невозможен |
| 10:46Z / 18:46 | пользовательский скрин | displayed32=99.9% | official pending |

## Альтернативные объяснения

1. **Raw-EV снова предпочёл дешёвую соседнюю корзину.** Подтверждается
   одновременными P32>P33 и выбором33 из-за цены4.76¢ против93¢.
2. **33°C оставался физически реалистичным в14:05.** Да: P33 была42%, поэтому
   сам по себе один paper-тест не абсурден. Ошибка — двойная экспозиция и
   отсутствие отдельного receiver32 lifecycle, а не запрет исследовать33.
3. **Stale timing преувеличил оставшийся прогрев.** Сильно поддерживается:
   timing passport отставал более чем на пять часов и всё ещё говорил
   `BEFORE_EXPECTED_WINDOW / HEATING_CONTINUES` после max32.
4. **Ранний 32°C мог быть неисполняемым.** Не исключено. Скрин не является
   стаканом, поэтому прибыльный контрфакт32 не заявляется.

## Три преимущества

| Edge | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | partial | exact max32 и P32>P33 были известны | probability/price allocation ушла в33 |
| Timing | no | exact receipt32 в12:30 local | нет receiver trigger; timing layer stale >5h |
| Execution | yes для33, unknown для раннего32 | 33 глубоко исполним по4.755¢ | 32 book в receipt window не сохранён; позднее93–99¢ |

## Что взяли и упустили

- Реальных/live сделок не было.
- Пять уникальных paper-entry groups: 28, 28, 29, 33, 33.
- 22 строки — это exit-policy варианты, их нельзя считать 22 независимыми
  сделками.
- Две 33°C группы имеют одинаковое время, token, price и probability, но
  разные signal families. Поздний доказанный full-position mark каждой:
  около `-$1.00766`.
- Позиция32 отсутствует. Статус: **missed by signal/lifecycle; execution
  unproven**.
- Поздние отклонения32 при93–99¢ были правильными и должны сохраниться.

## Ограниченные контрфакты

| Сценарий | Информация | Решение | Валидность |
|---|---|---|---|
| Фактический | max32 + stale timing + books | две покупки33 | PROVEN paper, adverse late marks |
| Winner32 в04:30 | exact receipt32 | купить по неизвестной цене | UNPROVEN: нет book/depth |
| Fresh timing gate | те же данные06:05 | не открывать новый upper33 без свежего timing | valid shadow hypothesis |
| Exposure dedupe | тот же token/time | максимум одна 33 entry group | valid; снижает дублированный риск без знания winner |
| Поздний32 | данные после07:03 | no-entry при99¢ | правильный safeguard |

## Связь с прошлыми случаями

- [`SHANGHAI_2026-08-12_PEAK_TRANSITION_27C_STALE_UPPER_REENTRY.md`](SHANGHAI_2026-08-12_PEAK_TRANSITION_27C_STALE_UPPER_REENTRY.md): reached27, но timing старше5ч позволил поздний upper29.
- [`GUANGZHOU_2026-08-12_EARLY_40C_VALUE_TRAP_AND_MISSED_39C.md`](GUANGZHOU_2026-08-12_EARLY_40C_VALUE_TRAP_AND_MISSED_39C.md): центральная39 имела большую probability, но капитал получил дешёвый40.
- `qingdao-2026-07-24`: прежний screenshot-only случай winner30; данных о
  стратегии/исполнении недостаточно, в denominator не включён.

В reviewed cohort `центральная/reached корзина известна, но дешёвый upper tail
получил капитал` теперь **4/4** matching detailed cases: Jeddah Aug11,
Chengdu Aug12, Guangzhou Aug12, Qingdao Aug12.

В отдельном stale-timing upper-reentry cohort: Shanghai Aug12 и Qingdao Aug12
— **2/2** matching detailed cases.

Learning fingerprint:

- `case_id`: `qingdao-2026-08-12-missed-32c-stale-timing-cheap-33c`
- `station_icao`: `ZSQD`
- `market_date`: `2026-08-12`
- `weather_regime`: rapid morning heating / reached32 / cooling after peak
- `information_trigger`: exact32 receipt then stale-timing model re-evaluation
- `failure_layer`: timing + signal lifecycle + portfolio dedupe
- `failure_mode`: receiver32 not emitted; stale timing authorized duplicate cheap upper33
- `opportunity_status`: 32 missed, execution unknown; 33 captured adverse
- `weather_edge`: partial
- `timing_edge`: no
- `execution_edge`: yes33 / unknown32
- `evidence_grade`: confirmed paper/source, official pending
- `repair_hypothesis`: fresh-timing hard gate, receiver lifecycle, same-token exposure dedupe, central-vs-tail allocation
- `repair_test_status`: forward_pending

## Проверка прежнего исправления

- Source identity/high-water repair работал: ZSQD exact max32 собран и PROVEN.
- Book/min-order/fee repair работал для33 и поздно правильно блокировал32.
- Stale-timing защита не была enforced для lab entry: поле времени сохранилось,
  но старый `HEATING_CONTINUES` участвовал в выборе.
- Central-vs-tail guard из предыдущих PSF уроков ещё не forward-proven.
- Strict Airport fail-closed сохранил безопасность, но не создал receiver32.

## Следующий честный тест

1. `REACHED_RECEIVER_VS_UPPER_V1`: после доказанного max B оценивать receiver B
   и upper B+1 одновременно, не отдавать slot только более дешёвому tail.
2. Hard shadow-gate: timing age должен быть меньше одного полного observer
   цикла; stale timing не может авторизовать upper entry.
3. Same-token/date/side dedupe между signal families до выделения paper capital.
4. Набрать минимум20 независимых reached-bucket station-days. Метрики:
   official after-cost PnL, winner capture, duplicate exposure, stale-timing
   entry rate, результат без крупнейшего winner.
5. Stop/rollback: gate блокирует доказанные fresh upper transitions Shenzhen
   Aug11–12 или ухудшает official PnL/proper score.

## Статус

`CONTRADICTED captured32 / five adverse non-winner entry groups / duplicate33
exposure / stale timing recurrence / displayed32 and exact max32 / official
pending / no production strategy change`.
