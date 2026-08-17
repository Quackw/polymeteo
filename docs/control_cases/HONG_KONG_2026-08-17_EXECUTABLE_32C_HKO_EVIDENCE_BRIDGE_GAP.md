# Гонконг / HKO — 2026-08-17, исполнимый YES32 и разрыв HKO evidence bridge

## Что проверяем

**Утверждение:** действующий Cycle5/6 причинно и исполнимо открыл paper YES32
не дороже20¢ после того, как официальный HKO-поток сделал 32°C следующей
ступенью, но до рыночного переворота 33→32.

**Вердикт: CONTRADICTED для фактического входа. PROVEN для существования
причинного исполнимого окна.** В 02:19Z HKO сообщил current/max31.4°C, а в
02:20:36Z YES32 имел bid8¢ / ask12¢ и достаточную глубину для полного `$1`
paper fill. HKO достиг 32.0°C в 03:08Z, затем 32.3°C. Ни Cycle5, ни Cycle6,
ни rotation/lag opportunity или position по HKO не создали.

Это не доказанная прибыльная стратегия: официальный Daily Extract ещё не
опубликован, а расчёт входа ниже — bounded counterfactual, не paper receipt.
Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-9fab757c-62ea-45cc-8c09-5f2c9433f994.png`, SHA-256 `8a7abf0514aac5e5a9b47442551438df37117a57f228c126c767a4ff907c3583` | 32°C отображается99.5%, 33°C <1%; график содержит поздний взаимный переворот | Observed / high; не доказывает fill/settlement |
| `hko_official_temperature_archive/snapshots_2026-08-17.jsonl` | HKO: max31.4 в10:10 local, 31.6 в10:30, 32.0 в11:00, 32.3 в11:20; bucket rule `one_decimal_floor` | Corroborated / high, provisional до Daily Extract |
| `temperature_ladder_books/books_2026-08-17.jsonl` | 02:20:36Z YES32 bid8/ask12¢; 8 акций по12¢ и дальнейшая ask13¢; min5; ask-depth `$9,098` | Atomic execution / high |
| Тот же журнал | YES32 ask: 16¢ в02:15, 12¢ в02:20, 10¢ в02:25, 7¢ в02:35, 18¢ в02:55, 25¢ в03:00, 26¢ в03:10, 45¢ в03:15, 59¢ в03:20 | Corroborated / high |
| `polymarket_day_ladder_replay_2026-08-17.json` | YES32 first ask33¢, peak/latest99.9¢; YES33 first46¢, peak61¢, latest0.4¢ | Executable ask-series / high; historical bid exit отдельно не доказан |
| Cycle5, Cycle6, rotation, pre-rotation lag states | HKO Aug17 opportunities отсутствуют | Corroborated / high |
| `atomic_probability_passport/latest.json` | HKO event/book присутствует и bucket rule верен, но `settlement_high_water_proof` и `source_authority_receipt` отсутствуют | Corroborated / high |
| `hko_official_temperature_latest.json` | На 18:50 local HKO max32.3, final not published; VHHH33°C только aviation context, `decision_influence=false` | Source authority / high |
| `official_weather_closeouts/latest.json` | HKO Aug17 `NO_EVIDENCE`, `station_day_registered_closeout_not_due` | Official passport / high |

Файловое время скрина — `2026-08-17T10:57:38Z`. Точный timezone/cursor
графика неизвестен.

## Причинная хронология

Гонконг: `Asia/Hong_Kong`, UTC+8. Settlement и physical station — HKO; VHHH
не имеет права устанавливать максимум рынка.

| UTC / local | Тогда доступная погода | YES32 book | Действие Polymeteo |
|---|---|---|---|
| 02:06 / 09:50 | HKO current/max31.1; новая floor-корзина31 уже достигнута | около14¢ | HKO collector и market book работают, но Cycle5/6 opportunity нет |
| **02:19–02:20 / 10:10–10:20** | **current/max31.4**, последовательный нагрев; exact-next floor32 | **bid8¢ / ask12¢**, `$1` полностью исполним, min5 | **пропущено evidence/signal bridge** |
| 02:25–02:35 / 10:25–10:35 | max31.5–31.6 | ask10¢→7¢ | второе дешёвое исполнимое окно также не превращено в opportunity |
| 02:55 / 10:55 | max31.6, current после короткого отката снова растёт | ask18¢ | последнее доказанное <=20¢ окно |
| 03:00–03:10 / 11:00–11:10 | HKO достигает32.0, затем max32.1 | ask25→26¢; `$1` уже ниже min5 | физическое подтверждение приходит до вертикали, но новый paper entry отсутствует |
| 03:15–03:20 / 11:15–11:20 | HKO достигает32.3 | ask45→59¢ | рынок начинает отдавать лидерство32 |
| 04:09–04:57 / 12:09–12:57 | current падает31.1→29.3, дождь2–3 мм/ч; max остаётся32.3 | 33 начинает терять лидерство | physical end-of-heating подтверждается, но дешёвое32 окно уже прошло |
| 07:55 / 15:55 | max32.3 неизменен | YES32 bid99.9¢; YES33 почти0 | полный рыночный переворот |
| 10:57 / 18:57 | max32.3, Daily Extract ещё не final | скрин32=99.5% | displayed result, не official settlement |

## Почему система пропустила

1. **HKO данные не потеряны.** Специальный official collector честно сохранял
   одну десятую градуса, local date и `one_decimal_floor`.
2. **Стакан не потерян.** Atomic ladder collector сохранял YES32 и достаточную
   ликвидность каждые пять минут.
3. **Два доказательства не соединились в Cycle5/6.** Текущий atomic passport
   содержит HKO market event, но не содержит обязательные
   `settlement_high_water_proof` и `source_authority_receipt`.
4. **Общий WU intraday builder намеренно исключает HKO**, потому что у города
   отдельный официальный источник. Но равнозначный HKO high-water adapter в
   Cycle5/6 evidence path отсутствует.
5. Поэтому строгий source gate не сделал плохой выбор — он вообще не получил
   допустимого HKO transition row. Это `missed by architecture/evidence
   coverage`, а не ошибка minimum-order или поздний reject.

## Альтернативные объяснения

1. **Рынок заранее торговал вероятность33°C.** Поддерживается ранним лидерством
   33 и VHHH max33, но VHHH не settlement station. Это объясняет цену, а не
   отсутствие системного HKO-кандидата.
2. **12¢ был тонким единичным принтом.** Против: на лучшем ask было8 акций,
   дальше большая глубина; исполнимость `$1` доказана.
3. **Поздний переворот вызван только дождём/охлаждением.** Дождь усилил конец
   нагрева, но HKO уже достиг32.3 и YES32 начал дорожать до него; оба механизма
   могли участвовать.
4. **32 на UI ещё может не быть официальным winner.** Верно; поэтому official
   HOLD PnL остаётся `NO_EVIDENCE`.

## Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | partial | settlement HKO31.4 rising made32 exact-next; later reached32.3 | terminal superiority over33 was not proven at entry time |
| Timing | yes at data layer | HKO+book pair existed ~48m before first32 print and before reprice | pair never became a strategy opportunity |
| Execution | yes | `$1` fills 8×12¢ + remainder at13¢; min5 and depth proven | no actual paper receipt |

## Что взяли и упустили

- Реальных/live сделок не было.
- Cycle5/6/rotation/lag не взяли ни32, ни33 по этому station-day.
- YES32: `missed by data-to-evidence architecture bridge`; earliest reviewed
  realistic window02:20Z.
- YES33: раннее лидерство и transient move видны, но покупать его задним
  числом как winner нельзя; HKO никогда не достиг33.
- Графический move 12¢→99.9¢ не равен фактическому PnL.

## Ограниченный контрфакт

При книге02:20:36Z `$1` principal покупал бы 8 акций по12¢ и ещё0.307692
акции по13¢: 8.307692 shares, VWAP12.037¢. По действующей 5% paper fee вход
стоил бы `$1.04398`. На доказанном позднем bid99.5¢ гипотетический выход дал
бы около `+$7.2201` after costs.

Это **не фактическая прибыль**: selector opportunity и receipt отсутствуют,
официальный исход pending. Дисциплинированный фактический baseline — `$0`.

## Повторяемость

Learning fingerprint:

- `case_id`: `hong-kong-2026-08-17-executable-32c-hko-evidence-bridge-gap`
- `station_icao`: `HKO`
- `market_date`: `2026-08-17`
- `weather_regime`: morning heating to32.3 / shower cooling / adjacent33 false leader
- `information_trigger`: HKO31.4 rising, next floor32 cheap and executable
- `failure_layer`: source-specific evidence adapter / strategy coverage
- `failure_mode`: official HKO high-water and market book coexist but mandatory Cycle5/6 proof fields are absent
- `opportunity_status`: missed by data/observer-to-strategy coverage
- `weather_edge`: partial
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: partial pending official
- `repair_hypothesis`: HKO-specific same-generation high-water proof adapter feeding existing frozen transition contract
- `repair_test_status`: forward_pending

Ближайший механизм — Aug14 HKO floor30: источник и floor semantics были
правильны, но exact floor basket не получила позицию. В двух подробных
post-upgrade HKO floor-selection cases (Aug14, Aug17) точная displayed/final
floor корзина пропущена `2/2`. Aug17 хуже по coverage, но лучше по execution:
здесь winner-like32 был реально доступен для `$1` по7–18¢.

Aug3 — ранний исторический контроль late reheating: HKO collector и книги
работали, но старая позиция25 блокировала замену. Это подтверждает, что HKO
проблема повторяется на разных слоях, но не является единым готовым правилом.

## Проверка прежних ремонтов

- HKO identity, local date, 0.1°C и floor rule: **SUPPORTED**.
- VHHH quarantine: **SUPPORTED, обязательно оставить**.
- Atomic book capture/minimum order: **SUPPORTED**.
- Cycle5/6 source-high-water coverage: **CONTRADICTED для HKO**.
- Reached-vs-next selector repair: **не мог быть честно протестирован**, потому
  что обязательный HKO evidence row не дошёл до стратегии.

## Следующий честный тест

Не менять пороги и не включать HKO через WU. Нужен узкий HKO adapter, который:

1. строит те же обязательные proof-поля из HKO official archive;
2. сохраняет `one_decimal_floor`, station/date/generation identity;
3. оставляет VHHH только контекстом с `decision_influence=false`;
4. запускается новой forward-only boundary в paper/shadow;
5. требует минимум20 независимых HKO station-days и считает TP25/50/90,
   open mark и official Daily Extract HOLD отдельно.

Успех — положительный after-cost deduplicated результат без крупнейшего winner
и без source mismatch. Любой HKO/VHHH contamination — немедленный quarantine.

## Статус

`partial: executable32 missed / HKO evidence bridge absent / official pending`.
