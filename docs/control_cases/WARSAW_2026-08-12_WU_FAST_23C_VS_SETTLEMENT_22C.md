# Варшава / EPWA — 2026-08-12, WU-fast 23°C против settlement-aligned 22°C

## Что проверяем

**Claim under test:** могла ли Polymeteo причинно и исполнимо купить `YES 22°C`
ниже 20¢ до поздней переоценки, используя именно ту погодную истину, по которой
будет рассчитан рынок.

**Вердикт: CONTRADICTED для чистого settlement-aligned входа; PARTIAL для
обнаруженной рыночной возможности.** Система сохранила fully executable
`PAPER_ENTRY`-наблюдение `YES 22°C` по `$1` VWAP `19¢`, но frozen receipt уже
содержал конфликт: оперативный `wu_fast_current` показывал maximum `22°C`, а
NOAA aviation и WU intraday settlement history — только `21°C`. Позже fast
поднял operational maximum до `23°C`, тогда как свежая settlement-aligned WU
история остановилась на `22°C`. Несмотря на явный контракт
`bucket_projection_status=not_permitted`, fast high-water продолжил определять
running max и выбор корзин в основной архитектуре.

На скриншоте `22°C` стоит около `91%`, `23°C` — около `9%`. Это сильное
подтверждение рыночного движения, но не официальный исход: WU daily closeout
на момент разбора ещё не финализирован.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `4e76dc62...c35f4e` | поздний transfer в 22°C: 22≈91%, 23≈9%; 24/26 около1% | Screenshot / medium; точный cursor графика отсутствует |
| `station_max_jump_forward_cohort_v1/observations_2026-08-12.jsonl` | исполнимый `$1` YES22 по19¢ и frozen source conflict 22 vs21 | Frozen forward receipt / high |
| `station_max_jump_atomic_v1/.../evidence_bundle.json.gz` | на fast23 авиационный max22 и WU intraday max21; fast помечен observation-only/not-permitted | Frozen source bundle / high |
| `atomic_probability_passport/latest.json` | поздний operational max23 сосуществует со settlement-aligned WU max22 | Primary atomic state / high |
| `temperature_ladder_books/latest.json` | поздние книги YES22 bid/ask85/91¢ и YES23 9/13¢ | Primary order books / high |
| `weather_architecture_repair_shadow_v1/observations_2026-08-12.jsonl` | новая архитектура после запуска продолжила выбирать receiver23/upper24 от fast high-water | Frozen repair observations / high |
| `official_weather_closeouts/latest.json` | официальный station-day closeout ещё pending | Official closeout surface / high |

## Хронология

Варшава local = UTC+2.

| UTC / local | Что было известно | Рынок | Действие системы |
|---|---|---|---|
| 05:38–07:40 / 07:38–09:40 | WU-fast max15→19°C | раннее распределение | jump observer собирал ступени |
| 10:09 / 12:09 | WU-fast прыгнул19→21°C | соседние корзины начали перестраиваться | atomic capture сработал |
| 11:19–11:24 / 13:19–13:24 | fast max22, но авиация21 и WU intraday max21 | YES22 bid/ask16/19¢; `$1`=5.263 shares; min5 выполнен | `JUMP_CURRENT_YES` записал PAPER_ENTRY observation, без денежного разрешения |
| 12:59 / 14:59 | fast current/max23; aviation max22; WU intraday max21 | YES23 bid/ask73/75¢; `$1` ниже min5 | operational fast закрепил running max23, хотя bucket projection для него запрещён |
| 13:15–14:45 / 15:15–16:45 | repair observer использует max23 | сначала receiver23 дорогой, позже снова 7–11¢ | выбирает receiver23 и иногда upper24; конфликт источников не блокирует позитивную корзину |
| 14:49–14:51 / 16:49–16:51 | WU intraday уже PROVEN и показывает max22; fast/aviation high-water23; официальный daily final отсутствует | YES22 bid/ask85/91¢; YES23 9/13¢ | основной atomic state всё ещё имеет running max23 |

## Что было бы с деньгами

Это **не фактическая позиция**, а bounded executable paper counterfactual:

- entry `YES 22°C`: principal `$1`, 5.26315789 shares по19¢;
- entry fee `$0.04050`, total cost `$1.04050`;
- поздний proven bid `85¢`;
- gross proceeds `$4.47368`, exit fee примерно `$0.03355`;
- after-cost mark: **`+$3.39963`**, ROI примерно **`+326.7%`**.

Если официальный settlement подтвердит `22°C`, theoretical hold PnL был бы
около `+$4.22266`. Пока closeout pending, ни mark, ни displayed 91% нельзя
называть реализованной прибылью.

## Почему мы не можем объявить это правильным входом

В момент дешёвой цены система знала две несовместимые истории:

1. fast operational current API уже говорил `22°C`;
2. авиационная станция и settlement-aligned WU hourly history подтверждали лишь
   `21°C`;
3. официальный daily history ещё не был завершён.

То есть цена была исполнима, timing был ранним, но **weather edge не был
settlement-authorized**. Поздний рынок мог оказаться прав насчёт 22°C, однако
это не превращает ранний противоречивый receipt в причинно доказанный вход.

## Повторяемость по Варшаве

Это не первый EPWA source-boundary случай:

- **May 6:** open-day WU summary ложным образом показывал 25–26°C против
  финального 24°C;
- **May 8:** open-day WU показывал верхний 13°C, тогда как финальный рынок и
  METAR path удержали 12°C;
- **May 13:** рынок платил за 13/14°C, но официальный airport path остановился
  на 12°C; open-day WU снова нельзя было считать финальной истиной;
- **Aug 12:** теперь fast operational high-water и settlement-aligned WU
  разошлись в противоположную сторону — 23°C против 22°C.

Точный denominator всех когда-либо просмотренных варшавских скринов не
восстановлен, поэтому честная формулировка: **как минимум три прежних EPWA
control case имеют тот же source/open-day failure layer**.

## Три преимущества

| Edge | Есть? | Почему |
|---|---|---|
| Weather | **no / conflict** | fast22/23 не совпадал с settlement-aligned21/22 |
| Timing | **yes** | 19¢ был сохранён до поздней переоценки |
| Execution | **yes** | two-sided book, `$1` fully filled, 5.263 shares >= min5, fee сохранён |

## Learning fingerprint

- `case_id`: `warsaw-2026-08-12-wu-fast-23c-vs-settlement-22c`
- `station_icao`: `EPWA`
- `weather_regime`: warmup into peak with operational/settlement source split
- `information_trigger`: WU-fast high-water 21→22→23
- `failure_layer`: source authority / architecture precedence
- `failure_mode`: observation-only fast source drives positive bucket and
  probability surface despite settlement-aligned disagreement
- `opportunity_status`: executable early paper counterfactual; no actual position
- `weather_edge`: conflicted
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for receipts/books; official outcome pending
- `repair_hypothesis`: separate operational and settlement-authorized maxima;
  fast source triggers capture only; positive bucket selection is quarantined on
  disagreement until repeated settlement-aligned confirmation
- `repair_test_status`: `failed_source_authority_guard`

## Следующий честный тест

1. `wu_fast_current` может запускать немедленный atomic snapshot, но не может
   единолично повышать settlement-authorized max или выбирать положительный YES.
2. Хранить два поля: `operational_high_water` и
   `settlement_authorized_high_water`; никогда не смешивать их в probability
   surface.
3. При расхождении ставить `SOURCE_CONFLICT`, замораживать новые положительные
   paper entries и сохранять обе книги/оба источника для replay.
4. Разрешать receiver только после повторного/settlement-aligned print либо
   явного согласия независимых источников с receipt time не позже book time.
5. Официальный WU daily final остаётся единственным доказательством winner.
6. Проверить этот guard минимум на 20 station-days и отдельно на прежних EPWA
   May6/May8/May13, чтобы ремонт не удалил настоящие late breakouts.

## Статус

`confirmed` для source conflict, timing и execution; `pending` для официального
winner и PnL. Формула/live/orders/risk/Telegram не менялись.
