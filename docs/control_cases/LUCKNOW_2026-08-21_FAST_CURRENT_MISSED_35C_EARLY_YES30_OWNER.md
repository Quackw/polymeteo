# Лакхнау / VILK — 21 августа 2026: быстрый поток остановился на 34°C, ранняя YES30 заняла день, 35°C появилась в почасовой истории позже рынка

## Простой итог

Скриншоты показывают победителя рынка `35°C` на 99.9% и обнуление `34°C`, но
это ещё не официальный settlement. Архив доказывает три отдельные вещи:

1. settlement-aligned оперативный поток VILK хорошо увидел непрерывный прогрев
   `30→31→32→33→34°C`, но его текущий endpoint так и не поднял дневной максимум
   выше `34°C`;
2. отдельный почасовой historical endpoint той же станции позже восстановил
   `35°C` в 14:30, 15:00 и 15:30 по Лакхнау; первая запись этого факта в нашем
   архиве появилась в 15:25:08;
3. экономический paper-слот уже с 08:31:51 занимала ранняя `YES30`, поэтому
   система не сопровождала последовательный exact-next переход до `YES35`.

Это не один дефект. Здесь одновременно видны **расхождение двух endpoint одной
станции**, **ранний застрявший владелец** и **задержка atomic capture после
reached-событий**.

## Контракт и источники

- Город: Лакхнау.
- Settlement station: `VILK`.
- Timezone: `Asia/Kolkata`.
- Market unit: `C`.
- Market: `highest-temperature-in-lucknow-on-august-21-2026`.
- Settlement source: Weather Underground daily history / `VILK`.
- Оперативный endpoint: `VILK:9:IN/observations/current.json`.
- Почасовой endpoint: `VILK:9:IN/observations/historical.json`.
- Bucket rule: nearest integer; исходные целые градусы не пересчитывались.

## Что видно на скриншотах

- В общем графике `35°C` отображается как `99.9%`, `36°C` и нижние корзины —
  ниже 1%.
- На отдельном графике `34°C` цена долго находилась примерно в диапазоне
  15–30%, поздно колебалась примерно до 45–65%, затем упала к нулю.
- Кнопка `0.1¢` снята уже после движения и не доказывает раннюю цену.
- График без bid/depth не доказывает исполнимый вход или выход.

## Погодная временная шкала

| Факт | UTC | Лакхнау |
|---|---:|---:|
| reached30, быстрый поток | 03:03:34 | 08:33:34 |
| reached31 | 03:36:06 | 09:06:06 |
| reached32 | 04:37:18 | 10:07:18 |
| reached33 | 06:14:41 | 11:44:41 |
| reached34 | 07:04:37 | 12:34:37 |
| почасовая история: 35°C | 09:00:00 | 14:30:00 |
| рынок YES35 меняется примерно с 33¢ на 98¢ | 08:55–09:00 | 14:25–14:30 |
| система впервые сохраняет почасовой 35°C | 09:55:08 | 15:25:08 |

Почасовая история затем удерживает 35°C в 15:00 и 15:30, после чего температура
снижается. Это не одно случайное округление: в одном causal payload сохранены три
последовательные получасовые строки `35°C` той же станции и календарной даты.

## Расхождение источников

Fast-current продолжал возвращать `temp=34°C, local_day_max=34°C` во всём окне,
когда historical endpoint позднее показал 35°C. В 18:10 по Лакхнау causal book
уже содержал retained high-water `35°C`, но одновременно:

- `operational_running_daily_max_c=34`;
- `official_history_running_daily_max_c=34` и день ещё открыт;
- `wu_intraday station_day_max_native=35`;
- `official_history_finalized=false`.

Следовательно, 35°C — сильное same-station intraday evidence, но не официальный
итог до D+1/D+2 finalization.

## Рынок и исполнимость YES35

Сохранённый стакан даёт реальные causal окна:

| Состояние | Время UTC | YES35 bid/ask | `$1` fill |
|---|---:|---:|---:|
| max29 | 02:50 | 4/7¢ | 7¢ |
| reached30 | 03:05 | 4/7¢ | 7¢ |
| reached31 | 03:40 | 7/11¢ | 11¢ |
| reached32 | 04:45 | 11/20¢ | 20¢ |
| reached33 | 06:20 | 14/19¢ | 19¢ |
| reached34 | 07:10 | 31/37¢ | 37¢ |
| atomic passport reached34 | 07:59 | 46/47¢ | 47¢ |
| перед финальным скачком | 08:55 | 31/33¢ | 33¢ |
| первый 35°C print | 09:00 | 95/98¢ | 98¢ |

До 09:00 стакан был исполним. Но ранние 7–20¢ сами по себе не были причинной
командой купить дальнюю корзину. Честное exact-next окно начинается после
reached34. В atomic passport на 07:59 модель давала `P(35)=40.0521%` при ask47¢,
то есть положительный ценовой edge в этой конкретной генерации не доказан.
Для более раннего ask37¢ в 07:10 нет сохранённой same-generation probability,
поэтому его нельзя задним числом объявлять готовой прибыльной сделкой.

## Что сделала система

Фактическая экспериментальная paper-позиция:

- стратегия `EXPERIMENTAL_PRE_HIT_NEXT_YES`;
- `YES30°C`;
- открыта 03:01:51 UTC / 08:31:51 local;
- средняя ask 2¢;
- 20 shares, principal $0.40, total cost $0.4196;
- status `OPEN`, latest mark `NO_EVIDENCE_missing_bid`;
- это не realized PnL и не official settlement.

Позиция была открыта до первого causal reached30 и затем не заменялась на
31→32→33→34→35. Ни canonical Edge Receipt, ни Transition V2 FULL/SIMPLIFIED
строка для `VILK|2026-08-21` не обнаружены. Atomic observer при этом сохранил
все пять reached-пакетов и книги.

## Проверенные производители

Проверены релевантные линии: operator experimental portfolio, station-max atomic
observer/passport, Edge Receipt v1, station-jump transition lifecycle,
unified opportunity lifecycle, strategy ledger и Transition V2 shadow observer.
Новая экономическая позиция найдена только в operator experimental portfolio;
atomic observer был read-only; остальные проверенные линии новой позиции VILK
за этот день не создали.

## Проверяемое утверждение

> Лакхнау повторяет общий отказ 21 августа: ранняя корзина занимает station-day,
> а правильная поздняя exact-next ступень остаётся только в causal evidence;
> дополнительно fast-current не видит подтверждённый почасовой пик той же станции.

### Вердикт

- **PROVEN:** fast-current max34; последовательность reached30–34; три строки
  historical35; время первого сохранения 35; книги YES35; ранняя paper YES30;
  отсутствие её replacement; отсутствие Edge Receipt/Transition V2 строки.
- **PARTIAL:** рынок начал reprice ровно около observation time 35°C, но источник
  информации других участников рынка не доказан.
- **NO_EVIDENCE:** официальный settlement; realized paper TP/PnL; same-generation
  положительный edge для ask37¢; прибыльность покупки ранних 7–20¢.
- **CONTRADICTED:** тезис, что быстрый current endpoint сам увидел reached35;
  тезис, что график 99.9% уже является официальным итогом.

## Связь с уже сделанным ремонтом

Paper `YES30` открыта до activation boundary
`server68-seoul-early-economic-freeze-v1-20260821T124211Z`. Поэтому сегодняшний
кейс не проверяет ремонт. После этой boundary новые
`EXPERIMENTAL_PRE_HIT_NEXT_YES` и `PRE_HIT_NEXT_BUCKET_NO` должны оставаться
observation-only.

Однако freeze раннего владельца не исправляет source divergence и не ускоряет
atomic capture. Эти две проверки должны идти отдельно, без нового фильтра и без
права intraday history автоматически открывать деньги.

## Следующая честная проверка

На следующих пяти VILK station-days проверить:

1. разницу fast-current high-water и intraday-history high-water;
2. лаг `observed_at → first_seen → book` для каждого нового максимума;
3. создание read-only exact-next receipt не позднее пяти минут после reached;
4. отсутствие раннего economic owner после freeze boundary;
5. отдельные FULL/SIMPLIFIED shadow-оценки с одной causal boundary;
6. официальный D+1/D+2 исход отдельно от paper mark и counterfactual.

Никакие реальные заявки, risk, Telegram, bucket selection, sizing, TP или
действующая cohort этим разбором не менялись.
