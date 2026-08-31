# Шэньчжэнь / ZGSZ — 2026-08-22, быстрые 33°C без доказанной station identity

## Простой итог

Скрин показывает финальный рыночный выбор `32°C 100%`; `33°C` перед этим
поднимались примерно к 70%, а затем обнулились. Это не только рыночное
колебание. Быстрый Weather Underground поток Polymeteo действительно сообщил
33°C, однако запись не содержала `observation_id/name`. Строгая история
расчётной станции рынка `45035 / Lau Fau Shan` позднее сохранила максимум 32°C
и не подтвердила 33°C.

Несмотря на отсутствие station identity, atomic-контур пометил быстрые 33°C как
`PROVEN` settlement maximum, поднял conditioning floor до 33°C и посчитал
следующую корзину 34°C. Это **PROVEN технический дефект provenance/conditioning**.
Денежного ущерба от Transition V2 нет: обе оценки оставались shadow-only и не
создавали позицию. Старая независимая paper-линия держит YES33 с раннего утра;
её нельзя приписывать Transition V2 или складывать с ним.

Live, реальные заявки, risk и Telegram не менялись.

## Главный проверяемый тезис

> До рыночного возврата к 32°C система получила причинно доказанное достижение
> 33°C именно расчётной станцией Lau Fau Shan.

**Вердикт: CONTRADICTED.** Быстрые 33°C наблюдались, но источник не доказал
station identity. Точная settlement history `45035 / Lau Fau Shan` остановилась
на 32°C. Поэтому событие нельзя использовать как причинный `reached33`.

Вторичный тезис — при корректном `reached32` корзина YES33 имела исполнимый
стакан до дальнейшего движения — **PARTIAL**: книга и оценки сохранены, а строгая
история позднее подтвердила 32°C. Но в момент решения быстрый источник всё ещё
не имел точного station identity, а YES33 уже стоили `32/34¢`.

## Источники и доказательства

| Источник | Что доказано | Класс |
|---|---|---|
| Скрин `codex-clipboard-00e2fc6e-2372-41c1-ac28-b74573837120.png`, SHA256 `814e8d81…` | UI показывает 32°C 100%; 33°C ранее росли примерно к70% | Observed / high для UI; не settlement и не fill |
| `weather_fast_current_source_v1` | Fast30/31/32/33 и времена наблюдения; в строках нет observation_id/name | Corroborated / high |
| `weather_source_intraday_observation_history_v1` | Exact identity `45035 / Lau Fau Shan`; строгий максимум32, без33 | Corroborated / high |
| Atomic station-max-jump bundles | Same-generation книги и ошибочная маркировка fast33 как PROVEN settlement reached | Corroborated / high |
| Transition V2 shadow journal | FULL/SIMPLIFIED оценки для30→31,31→32,32→33,33→34; позиций нет | Corroborated / high |
| Legacy operator portfolio | Отдельная ранняя paper YES33, HOLD_TO_SETTLEMENT | Corroborated / high |
| Official D+1/D+2 closeout | `station_day_registered_closeout_not_due` | NO_EVIDENCE |

Проверены восемь ограниченных поверхностей: fast source, strict intraday,
atomic bundles, Transition V2, calibration edge, legacy portfolio, Edge
Receipt/canonical ledger и official closeout. Полная вселенная всех writers не
доказана. В этих поверхностях противоположной экономической позиции не найдено.

## Временная линия

Контракт: Shenzhen, alias `ZGSZ`; ожидаемая settlement observation — `45035 /
Lau Fau Shan`; Asia/Shanghai; Celsius.

| UTC / Shenzhen | Событие | Причинный статус |
|---|---|---|
| 01:12:05 / 09:12 | fast current30; atomic book к01:16:10 | identity fast-потока не доказана |
| 02:12:00 / 10:12 | fast31; book к02:18:25 | observation→book около6м25с |
| 04:51:47 / 12:51 | fast32; book к04:56:04 | позднее подтверждено strict history |
| 06:11:42 / 14:11 | fast33; book к06:14:32 | strict Lau Fau Shan не подтверждает; identity conflict |
| strict hourly path | 28→29→30→31→31→32→32→31… | доказанный running max32 |
| screenshot | 32°C 100%, 33°C около0 | UI outcome; official pending |

## Что модель видела при корректируемом reached32

- Atomic book `04:56:04Z`:
  - YES32 `26/31¢`;
  - YES33 `32/34¢`, top ask size16, min order5;
  - пять YES33 стоили `$1.70`, то есть вход был технически исполним;
  - YES34 `18/24¢`, пять shares стоили `$1.20`.
- Transition V2 exact-next `32→33`:
  - FULL `58.59%`;
  - SIMPLIFIED `51.68%`;
  - обе оценки shadow-only, без economic authority.
- Strict receipt в тот момент ещё отставал и не доказывал reached32; поздняя
  история подтвердила его. Поэтому это перспективное, но не полностью
  причинно закрытое окно, а не доказанная прибыль.

## Что сломалось при fast reached33

Fast current сообщил33, тогда как:

1. запись не содержала observation ID/name;
2. exact strict station `45035 / Lau Fau Shan` на доступном срезе была ниже;
3. физический aviation context также не подтверждал33;
4. atomic request всё равно назвал событие settlement-station proof;
5. final Tmax surface была принудительно обусловлена минимумом33;
6. Transition V2 посчитал ложный exact-next `33→34`:
   FULL `26.24%`, SIMPLIFIED `20.63%`.

Книга в `06:14:32Z` была реальной: YES33 `15/25¢`, YES34 `4/5¢`.
Проблема не в стакане, а в том, что корзина34 была выбрана после
неподтверждённого settlement transition. Эти строки нельзя использовать для
обучения или доказательства `P(next)`.

## Денежные линии — раздельно

### Старая paper-позиция

- strategy: `EARLY_FORECAST_VALUE`;
- YES33, открыта `2026-08-21T23:51:45Z` / 07:51:45 local;
- entry ask21¢, 5 shares;
- principal `$1.05`, entry fee `$0.04147`, total cost `$1.09147`;
- mode `HOLD_TO_SETTLEMENT`, status OPEN.

При reached32 причинный bid YES33 был32¢ с достаточной глубиной. Продажа пяти
shares дала бы `$1.60`, или **+$0.50853 до exit fee** относительно total entry
cost. Это только ограниченный counterfactual: выхода не было.

- Realized paper TP: `0`.
- Open executable mark сейчас: `NO_EVIDENCE`.
- Official settlement/PnL: pending.
- Transition V2 paper position: отсутствует.

Скриншотный пик около70% не считается исполнимым выходом без bid/depth.

## Альтернативные объяснения

1. Fast endpoint смотрел на другую физическую точку, например Bao'an — возможно,
   но не доказано, потому что observation_id отсутствует.
2. WU показал transient33 и позднее исправил значение — также возможно.
3. Строгая история могла удалить короткий пик при ревизии — менее вероятно, но
   окончательно проверяется D+1/D+2 closeout.

Во всех трёх вариантах вывод одинаков: анонимный fast current нельзя маркировать
как точное settlement доказательство.

## Связь с прошлыми случаями

- 11–12 августа exact `45035 / Lau Fau Shan` давал полезные reached transitions,
  когда identity была доказана.
- 13 августа уже проявилась ловушка смешения operational ZGSZ и settlement
  history. Текущий случай повторяет именно этот слой.
- Предыдущая защита частично работает: строгий collector хранит правильную
  identity, а Transition V2 остаётся shadow-only. Но входная граница fast
  current→atomic conditioning всё ещё пропускает анонимный reached как PROVEN.

## Минимальный ремонт

1. Fast current обязан сохранить и сверить `observation_id/name` с ожидаемыми
   `45035 / Lau Fau Shan`.
2. При отсутствии/несовпадении identity создавать
   `SOURCE_IDENTITY_CONFLICT`: raw observation и диагностический receipt
   сохраняются, но событие не поднимает conditioning floor и не создаёт
   Transition V2 reached/exact-next.
3. Позднее противоречие strict history помечает fast event invalid/superseded и
   исключает его из calibration dataset; историю не удалять и не переписывать.
4. Отдельный уже известный дефект market adapter должен передать существующий
   same-generation atomic book в calibration edge, но только после исправления
   source identity.
5. Новая forward-only activation boundary; два новых ZGSZ station-day должны
   доказать exact identity fast source и D+1/D+2 reconciliation.

Не менять FULL/SIMPLIFIED, погодную формулу, bucket, sizing, TP, owner или
действующую cohort.

## Статус

`CONTRADICTED causal reached33 / PROVEN source-identity conditioning defect / PARTIAL exact-next33 opportunity at reached32 / official pending`.

