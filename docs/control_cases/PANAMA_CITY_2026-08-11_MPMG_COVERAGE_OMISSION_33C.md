# Панама, 11 августа 2026 — пропуск рынка и станции MPMG

## Короткий итог

Это не обычная ошибка выбора соседней корзины. Основной контур Polymeteo не
сохранил ни рынок Панамы, ни официальную settlement-станцию `MPMG`, поэтому не
мог оценить `YES 33°C`, открыть бумажную позицию или честно объяснить отказ.

Официальный контракт рассчитан в пользу `33°C`. Авиационные наблюдения MPMG
показывают причинный переход `32°C → 33°C` в 12:00 местного времени. Публичная
история цены `YES 33°C` ещё некоторое время оставалась около 22–24¢, прежде чем
рынок переоценил корзину к 93.5¢. Это подтверждает важное окно наблюдения, но не
доказывает исполнимый ask, глубину или результат сделки: локального стакана по
Панаме нет.

## Контракт и источник расчёта

- событие: `Highest temperature in Panama City on August 11?`;
- официальный источник: Weather Underground Daily Observations для
  `Marcos A. Gelabert Intl Airport`;
- ICAO: `MPMG`;
- корзины на скриншоте: `33°C`, `34°C`, `37°C`, `28°C or below`;
- официальный победитель: `33°C`;
- `MPTO` (Tocumen) не является взаимозаменяемой станцией для этого контракта.

## Причинная временная шкала

Все местные часы ниже — `America/Panama` (UTC−5).

| Местное время | UTC | MPMG | Публичная цена YES 33 | Публичная цена YES 34 |
|---|---|---:|---:|---:|
| 09:00 | 14:00Z | 30°C | 23.0¢ | 53.0¢ |
| 11:00 | 16:00Z | 32°C | 23.0¢ | 50.5¢ |
| 12:00 | 17:00Z | **33°C** | 23.0¢ | 58.5¢ |
| 13:00 | 18:00Z | 33°C | 24.0¢ | 58.5¢ |
| 14:00 | 19:00Z | 33°C | 38.0¢ | 44.5¢ |
| 15:00 | 20:00Z | 33°C, позднее VCSH/CB | 38.5¢ | 44.5¢ |
| 16:00 | 21:00Z | 32°C, дождь/CB | 93.5¢ | 5.5¢ |

Наблюдения MPMG удерживали 33°C до 15:11 местного времени. В 16:00 температура
снизилась до 32°C на фоне дождя и конвективной облачности. Поэтому 33°C была не
постфактум придуманной корзиной: станция прямо зафиксировала её за несколько
часов до финальной рыночной переоценки.

Цены в таблице — публичная история CLOB, а не сохранённые bid/ask/depth.
Исполнимость и PnL остаются `NO_EVIDENCE`.

## Что сохранила наша система

Проверены журналы server68 за 11 августа:

- temperature ladder books;
- source-aligned v12 decisions;
- airport degree-transition shadow;
- weather reprice strategy lab;
- atomic/peak/official-closeout/accounting state.

Ни в одном нет `MPMG`, `MPTO`, Panama City или slug этого события. В основном
executor registry и каноническом WU registry станции также отсутствуют.

При этом вспомогательные авиационные модули уже знают обе станции и прямо
запрещают подменять MPMG станцией MPTO. Значит защита от неверного аэропорта
есть, но она не подключена к основному market/source/books/strategy контуру.

## Почему пропустили

1. Событие Панамы не вошло в покрываемый universe основного контура.
2. Settlement-станция `MPMG` отсутствует в canonical WU/market registry.
3. Из-за этого не было causal source receipt, atomic snapshot всех корзин и
   сохранённого стакана.
4. Без этих данных никакая из новых стратегий не могла выбрать 33°C — случай
   исчез раньше формулы и фильтров.

Это подтверждённый **coverage omission**, а не доказательство плохой
вероятностной модели.

## Три края решения

- **Weather edge:** задним числом подтверждён MPMG; 32°C в 11:00 и 33°C в
  12:00 дали сильный физический переход. Проспективный модельный edge не
  вычислялся, потому что станции не было в цепочке.
- **Timing edge:** потенциально большой — публичная цена почти не отреагировала
  сразу после первого 33°C. Наш timing edge отсутствовал из-за coverage gap.
- **Execution edge:** не доказан. История цены не заменяет ask, глубину,
  minimum order, комиссию и проскальзывание.

## Сравнение с накопленной памятью

Панама повторяет внешний рисунок раннего перехода в соседнюю корзину, который
видели в Маниле и Куала-Лумпуре: рынок долго держит прежнего лидера, затем
переоценивает достигнутый следующий градус. Но механизм пропуска здесь новый:
в азиатских случаях рынок наблюдался и ошибалась логика/свежесть, а Панама была
полностью исключена до принятия решения.

## Безопасный ремонт и проверка

1. Добавить `MPMG` в canonical station/WU registry с точным contract binding.
2. Добавить Panama City event alias только к `MPMG`; сохранить жёсткий запрет
   на подмену `MPTO`.
3. Ввести coverage audit: каждое открытое weather-событие Gamma должно иметь
   station passport, source receipt и atomic books либо явный BROKEN reason.
4. Backfill 11 августа использовать только как исторический контрольный кейс,
   не как основание менять пороги стратегии.
5. Перед продвижением получить минимум два естественных forward-дня Панамы:
   same-generation все корзины, точная станция, свежий источник, полный стакан
   и отсутствие cross-airport contamination.

Live trading и реальные ордера этим кейсом не разрешаются.

## Repair status — 12 августа 2026

Coverage omission исправлен без изменения торговых порогов:

- `MPMG` добавлена в основной station registry, canonical WU registry,
  time oracle и market/source passport;
- Panama City привязана только к `MPMG`; `MPTO` сохранена как nearby aviation
  context и прямо запрещена как settlement substitute;
- mutable scanner registry и immutable executor release выровнены по одному
  hash, чтобы погодный daemon и market scanner не использовали разные universe;
- server174 создал `MPMG` в `day_state` и восстановил текущий максимум `28°C`
  за 12 августа;
- fresh topology canary нашёл 11 открытых child markets без issues, connection
  cache сохранил 22 YES/NO token rows, а server68 получил их штатным pull;
- ladder generation `75cabbbb-9dab-4aad-9ae3-17f59c401dd8` сохранила 220 MPMG
  decision rows; atomic получил MPMG с тем же generation ID и нулём generation
  и intraday-row mismatches.

Первая generation ожидаемо осталась `NO_EVIDENCE` по точному WU intraday
receipt: collector запускается до ladder и увидел новый MPMG target только после
первого capture. Это корректный fail-closed. В 10:45Z bounded fair rotation без
увеличения request cap получила `MPMG|2026-08-12` со статусом `PROVEN`. Следующая
generation `0791bc6b-58be-4f43-934a-24f860ba28d5` сохранила 22/22 MPMG rows с
одинаковым PROVEN receipt; atomic подтвердил тот же generation ID,
`source_missing=[]`, `row_generation_mismatches=0` и
`intraday_row_evidence_mismatches=0`.

Coverage/source/books chain теперь `PROVEN`. Model decision остаётся честно
`NO_EVIDENCE`: для новой станции пока нет run-matched calibration sample и
atomic сообщает `source_missing=['model_values']`. Нельзя подменять этот пробел
калибровкой MPTO или придуманной вероятностью; MPMG уже собирается как отдельный
forward station cohort.

## Cross-city station-contract audit — 12 августа 2026

После ремонта Панамы выполнена отдельная сверка всего текущего universe, чтобы
не оставить аналогичную скрытую подмену в другом городе:

- 49/49 configured city slugs совпали с 49 station identities свежего ladder;
- 49/49 официальных правил текущих Polymarket events совпали с configured
  settlement station, source family и market unit;
- 0 station mismatches, 0 source-family mismatches, 0 unit mismatches и
  0 missing events;
- свежие server68 ladder, WU intraday, atomic и finalized closeout artifacts
  дали 0 identity anomalies на своих station/date rows.

Кроме ручного daily audit, topology watchdog теперь сохраняет официальный
`resolutionSource` и текст правил, сравнивает их с station passport и переводит
любой mismatch в `settlement_contract_mismatch` /
`shadow_only_settlement_contract_repair`. Регрессии прямо доказывают, что
`MPMG` проходит, `MPTO` вместо MPMG блокируется, а nearby `VHHH` не может
заменить HKO. На свежих 49 событиях новый gate дал 49 matches, 0 mismatches и
0 no-evidence.

Это доказывает текущую конфигурацию и сегодняшние правила. Автоматический guard
нужен потому, что Polymarket может изменить resolution contract в будущем; при
таком изменении город должен остановиться до осознанного ремонта, а не молча
переключиться на другую станцию.

## Forward repair test — 14 августа 2026

Новый независимый день подтвердил именно coverage/identity часть ремонта:
основной ladder сохранил точный Panama City event, `MPMG`, все корзины и
двухсторонние книги; `MPTO` нигде не подменила settlement-станцию. Поэтому
прежний coverage repair получает статус `supported`, но не объявляется полным
модельным исправлением.

Отдельный пробел, уже отмеченный 12 августа, действительно проявился: для MPMG
по-прежнему не было run-matched model values/probabilities. Быстрый operational
источник увидел максимум 33°C в 17:23:54Z, когда сохранённый YES33 ещё находился
около исполнимых 19¢, но station-jump consumer не смог собрать точную atomic
generation, а authority-safe strategy не имела свежего settlement receipt и
кандидата. Точный WU settlement-family 33°C был впервые получен только в
18:50:07Z, после движения ask как минимум к 82¢.

Подробный кейс:
`PANAMA_CITY_2026-08-14_MPMG_33C_OPERATIONAL_TIMING_CALIBRATION_GAP.md`.
