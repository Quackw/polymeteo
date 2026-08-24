# Transition causal clock + feature diagnostics v1 — Dale Proof

## Простой итог

Ложное опоздание причинного стакана устранено без ослабления причинной
проверки. Transition V2 теперь считает моментом готовности atomic-пакета самый
поздний из уже сохранённых в нём часов события и exact-next стакана. Новый
стакан не запрашивается, соседний token не подставляется, поздняя цена не
используется.

Параллельная проверка «неполных признаков» показала, что перенос текущей погоды
работал: у UUWW и LTFM отсутствовали только три ставки замороженной исторической
карточки города. Это отсутствие доказательства, а не потеря при передаче.
Нули/default и поздняя история не добавлены; отказ теперь содержит точный
список отсутствующих полей.

## PROVEN

- На свежем EDDM enclosing event имел время `2026-08-24T12:20:16Z`, а
  exact-next role — `2026-08-24T12:20:16.157898Z`. Старый адаптер ошибочно
  объявлял сохранённый стакан поздним на `157.898 ms`.
- Новый адаптер использует максимум только уже существующих atomic clocks.
  Explicit `decision_at_utc`, если передан вызывающим кодом, не изменяется.
- Read-only replay того же EDDM bundle дал `SCORED`, exact causal book match и
  возраст стакана `0.0 s`.
- Read-only replay LTFM донёс exact causal book с возрастом `0.666318 s`, но
  сохранил честный `REJECTED`: отсутствуют
  `historical_plateau_context.rate`, `historical_reheat_context.rate` и
  `historical_reversal_context.rate`.
- Для UUWW/LTFM frozen profiles не содержат station rows; текущие погодные
  признаки (скорость/ускорение прогрева, прогноз, ветер, облака, осадки и время
  до пика) в frozen row присутствуют.
- Regression tests запрещают возврат к секундному enclosing clock и запрещают
  default/hindsight при отсутствующей городской истории.
- Targeted tests: `21 passed`.
- Full suite: `6093 passed`, `29 skipped`, `180 subtests`, failures `0`.
- Server68 runtime identity после установки: `217/217 PROVEN`.
- Git/local/server hashes совпадают для трёх затронутых runtime modules и новой
  boundary.

## PARTIAL

- Forward acceptance после boundary пока `0/2`. Нужны два новых независимых
  station-day, где reached → atomic → exact book → Transition evaluation
  проходит не более чем за 5 минут.
- На Server68 нет модуля `pytest`, поэтому regression suite выполнен в
  каноническом локальном окружении. Серверная проверка выполнена через
  `py_compile`, hash identity и read-only replay реальных server bundles.

## NO_EVIDENCE / UNPROVEN

- Нет доказательства, что отсутствующие исторические ставки UUWW/LTFM можно
  причинно восстановить. Они не восстановлены и не подменены нулями.
- Paper activation не разрешена до естественных `2/2`.

## CONTRADICTED

- Гипотеза «текущие погодные признаки теряются между atomic и Transition» для
  проверенных UUWW/LTFM противоречит данным: потеряны не текущие признаки, а
  отсутствует исходная frozen history для этих станций.

## Activation boundary

- `TRANSITION_CAUSAL_CLOCK_FEATURE_DIAGNOSTICS_V1_20260824T124649Z`
- Только новые естественные события после `2026-08-24T12:46:49Z` считаются в
  приёмку. Исторические строки не переписаны.

## Backup / rollback

- Server68 backup:
  `/opt/weather-hunt/backups/transition-causal-clock-feature-diagnostics-v1-20260824T124156Z`
- Rollback: восстановить три runtime modules и два manifests из backup,
  повторить identity audit. Позиции/state/journals не затрагиваются.

## Safety

- Trading mutations: `0`.
- Formula, FULL/SIMPLIFIED, bucket, threshold, sizing, TP, owner, positions,
  cohort и PnL не менялись.
- `decision_influence=false`, paper entry выключен.
- Live trading, orders, risk и Telegram выключены.

## Verdict

`PROVEN` для технического clock repair и честной диагностики признаков.
`NEEDS_EVIDENCE` для forward acceptance `2/2`.
