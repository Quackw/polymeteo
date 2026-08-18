# ТЗ: Exact Bucket Boundary Remaining Heat v1

Дата: 2026-08-18  
Статус: проект frozen paper/shadow upgrade  
Назначение: улучшить выбор соседней температурной корзины без изменения
действующих Cycle 4/5/6 и без включения live trading.

## 1. Проблема

Текущий Fast Causal Heating умеет причинно определить, что станция продолжает
нагреваться, и оценить оставшийся температурный прирост. Этого недостаточно для
точного выбора рыночной корзины.

Для рынка важен не следующий целый градус как абстракция, а пересечение точной
границы bucket interval. При nearest-integer контракте:

- из `31.4°C` до корзины 32°C требуется примерно `+0.1°C`;
- из `31.0°C` требуется примерно `+0.5°C`;
- одинаковый verdict `HEATING_CONTINUES` имеет разную торговую ценность в этих
  двух состояниях;
- поздний слабый нагрев может продолжаться, но быть недостаточным для
  пересечения следующей границы;
- временное охлаждение может смениться reheat, поэтому один последний slope не
  должен безусловно закрывать переход.

Повторяющийся PSF-дефект: модель видит движение, но выбирает соседнюю или
верхнюю корзину без достаточно точного ответа на вопрос «будет ли пересечена
следующая bucket boundary до окончания прогрева?».

## 2. Цель

Создать отдельный forward-only paper/shadow слой, который для каждого свежего
settlement-authorized station observation оценивает:

1. точное расстояние до следующей разрешённой bucket boundary;
2. распределение оставшегося причинного нагрева;
3. вероятность пересечения boundary до завершения дневного прогрева;
4. время, когда пересечение наиболее вероятно;
5. успевает ли система получить и обработать сигнал до market repricing;
6. существует ли причинный исполнимый market/limit paper-вход.

Слой не обязан угадывать финальный максимум утром. Он должен давать узкий
ответ: `cross next boundary`, `hold current bucket`, `uncertain/no trade`.

## 3. Что upgrade должен дать

- меньше ложных покупок верхнего хвоста;
- меньше пропусков почти достигнутой следующей корзины;
- явное различие между «температура ещё растёт» и «роста достаточно для
  пересечения корзины»;
- более ранний exact-next paper entry до рыночного переворота;
- корректное переключение на reached/current после доказанного окончания
  нагрева;
- измеримый station-to-market lag, а не визуальную оценку постфактум;
- отдельные причины отказа вместо общего `heating_not_proven`.

Прибыль не гарантируется. Upgrade считается полезным только после независимых
official closes и исполнимого after-cost результата.

## 4. Границы и безопасность

- Только paper/shadow.
- Live trading, orders, risk, Telegram и automatic promotion запрещены.
- Новая activation boundary обязательна.
- Никакого backfill PnL по старым скриншотам или позициям.
- Cycle 4/5/6, Weather-First Bridge, Fast Causal Heating и lag receiver не
  переписываются.
- Новый слой регистрируется как альтернативная overlapping strategy и не
  складывается с другими линиями.
- Official settlement, realized paper TP и open mark хранятся отдельно.
- Один `station + local_date + event` — один экономический риск.
- Settlement-authorized station определяет reached/current и официальный
  исход; быстрые источники дают только динамику и arrival timing.

## 5. Термины

### Current bucket

Единственный bucket interval, содержащий текущий settlement-authorized
running maximum.

### Next bucket

Следующий закрытый listed YES interval выше current bucket. Open upper tail не
считается exact-next до отдельного разрешения.

### Exact boundary distance

`next_bucket.low_c - authorized_running_max_c`.

Расстояние не округляется до целого градуса. Отрицательное или нулевое
расстояние означает, что topology/reached state требуют немедленной
перепроверки.

### Remaining heat distribution

Причинное распределение возможного дополнительного роста от текущего
наблюдения до окончания прогрева: low / median / high и калиброванная CDF, а
не одна точечная оценка.

### Boundary-cross probability

Вероятность, что remaining heat превысит exact boundary distance до frozen
terminal time.

## 6. Входные данные

### 6.1 Обязательные

1. Settlement-authorized station observation:
   - station ICAO;
   - local date/time;
   - observed temperature в native unit и °C;
   - running authorized maximum;
   - source observation timestamp;
   - ingestion timestamp;
   - generation identity;
   - authority/freshness receipt.
2. Market topology:
   - event/date identity;
   - token identity;
   - bucket interval low/high в °C;
   - market unit C/F;
   - bucket rounding rule;
   - current и exact-next listed buckets.
3. Causal market snapshot:
   - captured timestamp;
   - best bid/ask;
   - full retained bid/ask ladders;
   - order minimum;
   - `$1 VWAP`;
   - exact-minimum VWAP;
   - fees и book hash.
4. Existing Fast Causal Heating assessment:
   - same station observation epoch;
   - heating verdict;
   - remaining gain low/median/high;
   - climatological phase;
   - causal clock status.

### 6.2 Дополнительные погодные признаки

- последние timestamped station observations и slopes на окнах 5/10/20/40
  минут;
- ускорение/торможение нагрева;
- время без нового running high;
- локальное солнечное время и solar elevation;
- station-specific peak-time distribution p10/p50/p90;
- облачность и её изменение;
- shortwave/solar radiation, если доступно причинно;
- ветер: скорость, порывы, направление и изменение;
- влажность/dew point и изменение;
- осадки/гроза/source quality flags;
- AIFS/IFS и другие разрешённые forecast remaining-gain признаки;
- предыдущие forecast generations только если они были доступны в тот момент;
- station-specific observation cadence и ожидаемое время следующего report.

Отсутствующий дополнительный признак не заполняется будущим значением.

## 7. Causal clock contract

Для каждой оценки сохраняются четыре времени:

1. `station_observed_at_utc`;
2. `station_ingested_at_utc`;
3. `decision_computed_at_utc`;
4. `book_captured_at_utc`.

Обязательные производные:

- source arrival lag;
- compute lag;
- quote age относительно station observation;
- полный `station observation → executable receipt` lag;
- время до первого подтверждённого market move;
- потенциальное causal lead, если move произошёл позже receipt.

Book, появившийся после market move, не может доказывать ранний вход.

## 8. Модель состояний

Слой возвращает один из frozen verdict:

### `NEXT_BOUNDARY_CROSS_PROVEN`

- authority/identity/freshness чисты;
- current и exact-next topology однозначны;
- remaining heat distribution причинна;
- probability crossing выше заранее замороженного порога;
- conservative low-tail не противоречит переходу;
- terminal time ещё впереди;
- нет доказанного sustained cooling conflict.

Разрешён только exact-next YES.

### `CURRENT_BUCKET_HOLD_PROVEN`

- current bucket уже settlement-authorized;
- next-boundary cross недостаточно вероятен;
- нагрев ограничен или cooling started в разрешённой фазе;
- current bucket не инвалидирован новым high.

Разрешён только current YES.

### `REHEAT_WATCH`

- после охлаждения есть новые причинные признаки повторного нагрева;
- данных недостаточно для entry;
- сохраняется watch receipt, но paper position не создаётся.

### `UNCERTAIN_NO_TRADE`

Все остальные случаи. Причина обязательна и атомарна.

## 9. Расчёт crossing probability

### 9.1 Первая frozen версия

Использовать калиброванное распределение remaining gain из независимого
исторического набора и вычислять:

`P(cross) = P(remaining_gain_c >= exact_boundary_distance_c)`.

Нельзя использовать final daily maximum текущего дня или будущую generation.

### 9.2 Station/phase conditioning

Минимальные conditioning dimensions:

- station;
- local seasonal regime;
- phase относительно peak p10/p50/p90;
- observed recent slope class;
- cloud/wind regime;
- boundary distance band.

При малом sample используется иерархический/global fallback с явным widening
uncertainty. Нельзя создавать уверенность из малой выборки.

### 9.3 Thresholds

Численные entry thresholds не выбираются по сегодняшним winner-графикам.
Первый shadow-период должен сохранять всю probability surface и сравнивать
заранее заданный небольшой набор threshold policies. До forward evidence
никакая policy не становится основной.

## 10. Phase и cooling conflict

Обязательные правила:

- два или более свежих lower prints после running high создают cooling
  conflict;
- продолжение старого утреннего heating verdict не может перебить более свежие
  lower prints;
- новый high автоматически снимает старый cooling conflict, но требует новой
  generation оценки;
- reheat подтверждается только новыми timestamped признаками после cooling;
- phase определяется по station-local времени и station-specific peak
  distribution, не универсальным часом для всех городов.

## 11. Execution contract

После выбора корзины:

1. попробовать `$1` market-taker paper fill;
2. если не проходит order minimum — купить ровно minimum shares;
3. общий total-cost cap `$5.25` сохраняется;
4. средний вход выше 80¢ запрещён для TP25 policy;
5. market и limit — альтернативные линии одного риска;
6. incomplete/one-sided/stale book блокирует entry;
7. price никогда не выбирает корзину;
8. дальние `+2` и upper-tail baskets запрещены в v1.

## 12. Lifecycle и замена

- Opportunity создаётся immutable receipt.
- Если next bucket достигнут, он становится current/reached.
- Перед любым новым upper entry обязательна полная re-evaluation boundary.
- Старый leg не удаляется и не меняет исторический PnL.
- Replacement разрешён только после доказанной инвалидации и с новым causal
  receipt.
- Все legs остаются одним station-day economic risk.

## 13. Выходы

- TP25/TP50/TP90 считаются только по полному sell bid VWAP с depth и fee.
- График/mid/last price не является выходом.
- Каждая TP policy — отдельная альтернативная paper policy; их PnL не
  суммируется между собой.
- Official HOLD закрывается только exact token settlement.
- Open mark не складывается с realized TP или official settlement.

## 14. Причины отказа

Минимальный словарь:

- `settlement_authority_not_clean`;
- `station_event_date_identity_mismatch`;
- `market_unit_or_bucket_rule_unproven`;
- `current_bucket_ambiguous`;
- `exact_next_bucket_missing_or_open_tail`;
- `source_observation_stale`;
- `remaining_heat_generation_mismatch`;
- `remaining_heat_distribution_unproven`;
- `boundary_cross_probability_below_policy`;
- `cooling_conflict_fresher_than_heating_signal`;
- `terminal_time_passed`;
- `causal_book_missing_or_stale`;
- `two_sided_depth_missing`;
- `adaptive_minimum_above_cap`;
- `entry_price_cannot_support_tp25`;
- `station_day_risk_already_owned`;
- `market_already_repriced_before_receipt`.

Нельзя сворачивать всё в общий `no_heating`.

## 15. Выходные артефакты

Отдельные:

- frozen contract JSON;
- activation manifest;
- append-only assessment journal;
- opportunity state;
- latest operator report;
- threshold-comparison shadow report;
- lag distribution report;
- official closeout report;
- economic dedup registration;
- runtime identity manifest.

Product API не читает слой напрямую до отдельного promotion decision.

## 16. Метрики

### Weather quality

- next-boundary Brier score;
- reliability/calibration curve;
- false cross и missed cross;
- accuracy по boundary distance bands;
- accuracy по station/phase/cloud/wind regimes;
- результат после исключения крупнейшего station-day.

### Timing

- station arrival lag p50/p90;
- compute lag p50/p90;
- quote age;
- causal lead до market repricing;
- доля возможностей с lead >0, >2, >5 и >10 минут.

### Execution

- candidates seen / selected / executable / filled;
- fixed `$1` против exact minimum;
- market против limit;
- capital deployed;
- spread/fee/slippage;
- non-markable positions.

### Profit evidence

- official HOLD PnL;
- TP25/50/90 отдельно;
- PnL без крупнейшего winner;
- winner concentration;
- capital-weighted return;
- количество independent official closes;
- overlapping risk count, обязательное значение 0.

## 17. Контрольные случаи

Обязательный replay без использования их outcome в features/threshold fitting:

- Guangzhou 17–18 Aug: correct34 и minimum bridge;
- Wellington18: reached12 против upper13;
- Seoul18: fresh cooling против upper32;
- Busan18: terminal step-skip к 31;
- Manila18: transient28 / correct29 / wrong30 lock;
- Hong Kong18: replacement после invalidation;
- Beijing/Wuhan17: reheat pattern;
- Helsinki/Tel Aviv18: положительные paper TP controls.

Replay проверяет контракт и объяснимость. Доказательством прибыли являются
только новые post-boundary station-days.

## 18. Acceptance / Dale Proof

### Technical PROVEN

1. Все четыре causal timestamp сохраняются.
2. Exact boundary distance совпадает с topology и rounding rule.
3. Ни один future observation/generation не попадает в feature vector.
4. Price не влияет на basket selection.
5. `+2`/upper-tail не может быть выбран.
6. Adaptive minimum применяется только после weather selection.
7. Reached target активирует TP и повторный проход идемпотентен.
8. Один station-day не получает двойной capital ledger.
9. Official/TP/open mark разделены.
10. Старые receipts baselined, backfill entries/PnL равны 0.
11. Runtime SHA/path/unit/state identity доказаны.
12. Live/orders/risk/Telegram остаются false.

### Trading review

Минимум 20 независимых official station-days после activation boundary и:

- положительный after-cost результат;
- положительный результат без крупнейшего winner;
- ограниченная winner concentration;
- положительный causal lead у существенной доли исполненных входов;
- correct-bucket rate лучше frozen Fast Causal Heating baseline;
- no-trade baseline и current-bucket baseline показаны рядом;
- ни одной непереоцениваемой позиции, скрытой из итогов.

## 19. Stop conditions

Остановить/не продвигать слой, если:

- crossing calibration хуже baseline;
- прибыль держится на одном winner;
- большинство сигналов появляется после market repricing;
- min-order sizing увеличивает capital без улучшения after-cost результата;
- cooling conflicts систематически игнорируются;
- source identity/freshness невозможно доказать;
- duplicate economic exposure больше 0;
- появляется влияние на live/orders/risk/Telegram.

## 20. Ожидаемый итог

Upgrade должен превратить общий сигнал «идёт прогрев» в исполнимое решение:

`точный authorized max → расстояние до boundary → распределение остатка
прогрева → вероятность crossing → causal lead → выбранная корзина →
исполнение → TP/official closeout`.

Главный критерий успеха — не число новых входов, а рост доли правильных,
своевременных и исполнимых корзин с независимым положительным after-cost
результатом.
