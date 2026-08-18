# Веллингтон / NZWN — 18 августа 2026: правильная 12°C отклонена, после достижения куплена 13°C

## Что проверяем

**Claim under test:** Polymeteo мог причинно и исполнимо открыть paper YES 12°C
примерно по 29¢ до достижения 12°C и до финальной переоценки рынка.

**Вердикт: PARTIAL.** Timestamped evaluation доказывает, что система заранее
выбрала exact-next 12°C и увидела bid/ask 25/29¢. Пять минимальных shares
требовали $1.45 principal, поэтому фиксированный $1 не проходил. Однако в
сохранённой evaluation нет полного ask-ladder и комиссии для exact-minimum
исполнения, поэтому реалистичный fill пяти shares остаётся не полностью
доказанным. Фактический paper-вход в YES 12°C отсутствует.

Отдельно **PROVEN**: после достигнутого station maximum 12°C старый transition
контур открыл paper YES 13°C по 13¢. На пользовательском скрине 12°C
отображается 99.9%, а 13°C не является показанным победителем. Это повторяет
ошибку `correct exact-next rejected -> later upper neighbour admitted`.

## Доказательства

| Источник | Что доказывает | Статус |
|---|---|---|
| Пользовательский скрин | 12°C отображается 99.9%; линия долго была примерно 25–35%, поздно падала около 10%, затем выросла к 85–100% | observed / high для UI |
| `station_jump_transition_lifecycle_v1/state.json` | ранняя evaluation YES12, поздний paper entry YES13, причины отказа и transition context | corroborated / high |
| `market_observations_2026-08-18.jsonl` | причинные bid ladders для сопровождения YES13 и подтверждённый running max12 | corroborated / high |
| `official_weather_closeouts/latest.json` | closeout ещё не due; official daily max отсутствует | corroborated / high |

Скрин: SHA-256
`5c3737c443613095f10e0aa4105f4704686f584c492415a3e11522d9195c5965`,
mtime `2026-08-18T11:07:30Z`.

## Что происходило

В августе Wellington использует `Pacific/Auckland = UTC+12`.

| UTC / Wellington | Что было известно тогда | Рынок и действие |
|---|---|---|
| 17 Aug 18:27 / 18 Aug 06:27 | running settlement-authorized max был 11°C; фаза `EXPECTED_PEAK_WINDOW`, verdict `HEATING_LIMITED` | exact-next YES12: bid25¢ / ask29¢; REJECTED из-за fixed-$1 minimum, entry price cap и exchange-valid size |
| 17 Aug 22:20 cutoff / 10:20 local | к следующему решению retained max уже12°C | текущей целью стал exact-next13°C |
| 17 Aug 22:54–22:56 / 10:54–10:56 | max12, до ожидаемого p50-пика около99 минут | paper YES13 открыт: ask13¢, bid11.6¢, 7.6923 shares, total cost $1.0435 |
| 18 Aug 00:03 / 12:03 | max12 сохранялся; 13°C ещё не достигнута | executable bid YES13 4.5¢; after-cost mark примерно −$0.714 |
| 18 Aug 05:16 / 17:16 | max12 сохранялся; 13°C не достигнута | best bid0.1¢ имел только6.41 shares, недостаточно для полного выхода7.6923 shares |
| 18 Aug 11:07 / 23:07 | пользовательский скрин | 12°C displayed99.9%; это ещё не official settlement |

## Альтернативные объяснения

1. **Основное:** fixed-$1/minimum/cap отклонили правильный ранний exact-next,
   затем station-day lifecycle допустил верхнего соседа после достижения12.
   Это прямо подтверждено двумя evaluation/position records.
2. **Microstructure:** ask29¢ мог не иметь пяти shares либо исчезнуть до
   следующего observer pass. Полного раннего ask-ladder нет, поэтому execution
   verdict остаётся PARTIAL.
3. **Поздний рыночный шум:** резкий провал линии12 перед ростом мог быть тонким
   стаканом, а не новой погодной информацией. Без cursor timestamps он не
   используется как доказательство причинного окна.

## Три преимущества

| Edge | Вердикт | Причина |
|---|---|---|
| Weather | **yes / bounded** | при max11 система правильно выбрала ровно следующий градус12, который позднее был физически достигнут |
| Timing | **yes for detection, missed for action** | evaluation12 существовала примерно за4ч27м до paper13 и до поздней переоценки |
| Execution | **unknown / partial** | top bid/ask и min5 известны; полный ask-ladder, fee и exact-minimum fill не сохранены |

## Что взяли и упустили

- YES12: `seen and filtered`; фактической paper-позиции нет.
- YES13: `captured and executable`, но корзина не была достигнута; TP не
  реализован, official closeout pending.
- Теоретический displayed move YES12 не считается PnL.
- Realized paper TP: `$0`.
- Open mark YES13 не объявляется одной цифрой: последний сохранённый bid не
  покрывает полный размер позиции.
- Все ветки NZWN18 — один station-day economic risk и не складываются.

## Связь с прошлыми случаями

Ближайшие Wellington-кейсы:

- `wellington-2026-08-14-reached-13c-paper-capture`: достигнутая exact-корзина
  была взята до переоценки;
- `wellington-2026-08-15-false-12c-leader-missed-13c`: правильная exact-next13
  была видна, но actual exposure ушёл в14/15;
- текущий NZWN18: правильная exact-next12 отклонена, затем куплена13.

В узком comparable cohort Wellington14/15/18 механизм under-selection
правильной нижней/точной корзины присутствует `2/3` (15 и18 августа). Это не
доказывает общий процент по всем рынкам, но подтверждает повторение именно в
морском Wellington lifecycle.

### Learning fingerprint

- `case_id`: `wellington-2026-08-18-missed-12c-minimum-wrong-13c`
- `station_icao`: `NZWN`
- `market_date`: `2026-08-18`
- `weather_regime`: maritime limited heating / exact-next transition
- `information_trigger`: settlement-authorized max11, later max12
- `failure_layer`: execution gating plus station-day lifecycle
- `failure_mode`: correct exact-next rejected by fixed-$1/minimum/cap; later
  upper neighbour admitted after the correct degree was reached
- `opportunity_status`: correct basket seen and filtered; execution partial;
  wrong upper basket captured
- `weather_edge`: yes / bounded
- `timing_edge`: yes for detection
- `execution_edge`: unknown
- `evidence_grade`: partial
- `repair_hypothesis`: route exact-next candidates blocked only by fixed-$1
  through adaptive-minimum execution, and re-evaluate reached/current before
  admitting a new upper neighbour
- `repair_test_status`: `not_tested` for weather-first adaptive bridge runtime;
  adaptive-minimum standalone did not create this NZWN position

## Проверка прежнего исправления

Adaptive-minimum runtime уже существовал, но в его state нет NZWN18 entry. Это
не означает, что minimum repair математически неверен: reviewed receipt пришёл
из старого station-jump lifecycle и не был преобразован в adaptive candidate.
Следовательно, обнаружен **bridge/coverage gap**, а не причина снимать
settlement или identity guards.

Weather-first adaptive bridge по handoff ещё не имел доказанного server
activation для этого окна, поэтому этот случай честно не тестирует его как
forward repair. Результат: `not_tested`, не `failed`.

## Следующий честный тест

Отдельная forward-only shadow-линия должна:

1. принимать только clean exact-next receipt с settlement-authorized max;
2. если единственный блок — `$1 < minimum shares`, считать exact-minimum VWAP
   по полному causal ask-ladder в пределах существующего cap `$5.25`;
3. после достижения target сначала переоценивать reached/current корзину и
   фазу нагрева, а не автоматически перескакивать на верхнего соседа;
4. считать успех по executable entry + TP/official отдельно;
5. не ослаблять station/date/token/generation и settlement safeguards.

Минимальная forward-выборка: 20 независимых station-days; основной показатель
— доля случаев, где правильная exact-next не теряется только из-за minimum, и
PnL без крупнейшего winner. Stop condition — рост дальних upper-tail entries
или любой identity/source mismatch.

## Статус

`partial`; official settlement pending. Live trading, orders, risk и Telegram
не менялись.
