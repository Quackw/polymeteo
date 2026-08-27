# Веллингтон 27 августа 2026 — поздний 13→14, правильный отказ модели и разрыв NOAA-universe

## Проверяемое утверждение

Могла ли текущая Polymeteo причинно купить `YES14` до финальной переоценки рынка, и дошёл ли доказанный переход `NZWN 13→14` до основного Transition V2?

Вердикт: **частично подтверждено**. Причинный и исполнимый стакан `YES14` существовал, но модель обоснованно отклоняла его как отрицательный value; основной Transition V2 карточку не получил из-за доказанного рассогласования динамического NOAA-контракта и жёсткого списка станций в source bridge. Прибыль не доказана: paper-позиции не было, официальный settlement ещё не наступил.

## Якорь скриншотов

- Общий рынок показывает `14°C 98%`, `15°C 2%`, остальные видимые корзины ниже 1%.
- Отдельный график `YES13` показывает позднюю резкую волатильность и последующее падение к 0%.
- Скриншоты не доказывают стакан, fill, точное время сделки или официальный settlement.
- SHA256: `912c8e7aec1adb19492e45d00c09478c5b0a1b238571773b8e1948410a9c58ed`, `2625c68140483565411d52bf537ed40e7b656ccaddd9203e9247c8c5854c11bd`.

## Контракт и источники

- Событие: `highest-temperature-in-wellington-on-august-27-2026`.
- Station/day: `NZWN / 2026-08-27`, timezone `Pacific/Auckland`, native unit `C`, whole-degree buckets.
- Свежий контракт Polymarket: `NOAA_WRH`, поле `Temp`, primary URL `weather.gov/wrh/timeseries?site=nzwn`; WU — только secondary при недоступности NOAA.
- Runtime source-authority audit: `EXACT_MATCH`, authorized max `14°C`, atomic source `accumulated_noaa_metar`.
- Старый configured passport всё ещё сообщает `WU`; runtime правильно помечает `configured_source_family_drift:WU!=NOAA_WRH`.

## Причинная временная шкала

| UTC | Доказанный факт |
|---|---|
| `07:30` | NOAA/METAR наблюдение `13°C`. |
| `07:36:12` | Polymeteo впервые увидела этот high-water; identity `PROVEN`. |
| `07:40:56` | Atomic book: `YES14` bid/ask `14/25¢`, ask size `19.57`, order minimum `5`. `NO13` bid/ask `12/26¢`. |
| `07:41:20` | FULL `P(13→14)=1.2251%`; SIMPLIFIED `0.6731%`. Shadow causal model card полностью сформирована. |
| `08:26:57` | До появления 14°C рынок уже поднял `YES14` до bid/ask `80/84¢`; `YES13` упал до `11/15¢`. |
| `08:30` | Наблюдение `14°C` на NZWN. |
| `08:31:02` | Рынок уже `YES14 91/95¢`, `YES13` ask `1¢`; наш authoritative high-water ещё равен `13°C`. |
| `08:35:10` | Polymeteo впервые увидела NOAA/METAR high-water `14°C`. |
| `09:15:12` | WU впервые доставил тот же максимум `14°C`, то есть примерно на 40 минут позже NOAA/METAR path. |
| `11:08:24` | Наблюдаемый book `YES14` bid/ask `96.9/99¢`; official closeout всё ещё `station_day_registered_closeout_not_due`. |

## Исполнимость и экономика

- В `07:40:56` пять обязательных shares `YES14` исполнялись на первом ask-level по `25¢`: gross `5 × 0.25 = $1.25` до комиссии.
- При наблюдаемом bid `96.9¢` gross mark был бы `$4.845`, gross gain `$3.595` до комиссий. Это только контрфактический mark, не PnL стратегии.
- FULL оценивал исход в `1.225%` против ask `25%`; поэтому value-policy должна была дать `REJECT`. Ремонт доставки сам по себе не превратил бы этот случай во вход.
- После фактического наблюдения `14°C` источникового преимущества уже не было: рынок начал переоценку до наблюдения и был около `95¢` раньше нашего first-seen.

## Сверка производителей

| Producer | Результат |
|---|---|
| Atomic probability passport | `PROVEN`: source, model, exact token, immutable books и hashes сохранены. |
| Source Lead causal model | `PROVEN SHADOW`: отдельная карточка `13→14`, exact `YES14`, FULL/SIMPLIFIED оценки. |
| Station max jump source bridge | `CONTRADICTED`: NZWN не входит в жёсткий `NOAA_WRH_SETTLEMENT_STATIONS={UUWW,LLBG,LTFM}`, поэтому request не создаётся. |
| Transition V2 Canary1 | NZWN-card отсутствует; общие `20 atomic → 20 requests → 20 cards`, `delivery_gaps=0` не видят pre-intake exclusion. |
| Natural paper bridge | NZWN position отсутствует; historical PnL не создавался. |
| Airport degree transition shadow | Отдельно наблюдал `NO13` около `54¢`, но его `$1` fill равен только `1.8519 shares` и не удовлетворяет venue minimum `5`; не считать строгой сделкой Transition V2. |
| Official closeout | `NO_EVIDENCE`: день зарегистрирован, closeout ещё не due. |

## Корень проблемы

`SOURCE_AUTHORITY_BRIDGE_UNIVERSE_DRIFT`: event-contract/source-authority уже динамически признал `NZWN` как NOAA/WRH, но source bridge использует устаревший статический набор из трёх станций. Исключение происходит до `valid_atomic_transitions`, поэтому обычный `delivery_gaps=0` создаёт ложное ощущение полного покрытия.

Это **не** причина упущенной прибыли в данном конкретном входе: даже при исправной доставке модель отвергла бы ask `25¢`. Но это реальная причина отсутствия честной карточки `ENTER/REJECT` и отсутствия NZWN в стабилизационной выборке.

## Безопасный следующий тест

Не менять модель. В отдельном delivery/source repair заменить статический universe моста на доказанный runtime event-contract universe, сохранив fail-closed identity. Добавить regression `NZWN NOAA_WRH contract → reached request → card` и health-счётчик `authoritative_reached_events_excluded_before_intake`. После новой boundary дождаться естественного NZWN step и потребовать:

`NOAA receipt → atomic snapshot → transition request → Transition V2 card → REJECT/ENTER`.

Старый случай оставить диагностическим; paper PnL задним числом не восстанавливать.

