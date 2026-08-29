# Source-trigger / full-ladder decouple V1

Дата установки: `2026-08-29`  
Boundary: `SOURCE_TRIGGER_FULL_LADDER_DECOUPLE_V1_20260829T114800Z`  
Режим: `PAPER/SHADOW ONLY`  
Вердикт установки: `TECHNICAL PROVEN / NATURAL LATENCY 0 OF 2`
Расширенный natural verdict: `CONTRADICTED`

## Причина

После exact-causal fast path оба source-trigger unit сначала вызывали
единственный canonical bridge и создавали exact atomic request, но затем всё
ещё запускали полный `weather-temperature-ladder-books.service`. Поэтому
каждый новый/транспортированный high-water мог породить дополнительный
1,760-token capture между штатными пятиминутными cycles.

На свежем Server68 full ladder потреблял около `32-36 CPU-s` за cycle и писал
сотни строк в горячий journal. Между timer ticks наблюдались дополнительные
старты в `11:03`, `11:05`, `11:07`, `11:27`, `11:29` и `11:31`. Это
конкурировало с единственным atomic worker и раздувало disk projection.

## Ремонт

Из двух unit удалён только второй `ExecStart`, запускавший full ladder:

- `weather-source-first-seen-reached-trigger-v1.service`;
- `weather-source-high-water-receipt-trigger-v1.service`.

Canonical `weather-station-max-jump-source-bridge-v1.service` сохранён как
единственный request writer. `weather-station-max-jump-atomic-v1.service`
сохранён как единственный exact event/token/book writer. Полный ladder не
удалён: его timer остаётся `enabled/active` и продолжает создавать общий
пятиминутный audit snapshot.

## Проверка

- Focused suite: `106 passed`.
- Full suite: `6476 passed, 29 skipped, 182 subtests passed`.
- `systemd-analyze verify`: passed для обоих staged units.
- No-pending canary обоих triggers: штатный `exec-condition`, requests `0`.
- Между `11:47Z` и `11:50Z` transport trigger проверял receipt примерно
  каждые 10 секунд, first-seen trigger шёл по executor pulls; дополнительных
  full-ladder starts было `0`.
- Ближайший штатный ladder timer запустил ровно один cycle в `11:50:41Z`; он
  завершился success в `11:51:29Z`, `32.462 CPU-s`, `errors=0`, `1760/1760`.
- Runtime topology: `PROVEN 123/123`, canonical entrypoints `133/133`, shared
  write targets `0`.
- Runtime code identity: `PROVEN`.
- Paper evidence health: `NEEDS_EVIDENCE`, broken checks `0`.
- Deadman: `PROVEN`; disk projection восстановилась примерно с `93.97%`
  до `86.03%` к UTC rollover.
- `systemctl --failed`: empty после natural health recovery.

Hash natural-paper state остался неизменным:
`8601db93605f26724214645a456a33d1e5e524dd15741c01099c8bc2c74c1786`.
Atomic requests/results также не изменились во время installation canary.

## Честный latency status

Fleet report всё ещё содержит один старый post-`07:48Z` SLA miss:
`LIMC`, source first seen `11:27:09Z`, exact book `11:32:58.513923Z`,
`349.513923s`. Этот случай произошёл до новой `11:48Z` boundary и не
переписывается.

Natural acceptance после новой boundary: `0/2`. Требуются два новых
независимых station-day с delivery gaps `0`, exact identities и
`source_first_seen -> exact book <=300s`. До этого следующий resource offload
не активировать.

## Расширенная natural-проверка 14:43Z

Первоначальные `0/2` выше являются корректным состоянием в момент установки,
но больше не являются текущим результатом. Read-only повторная проверка
`latest.json` на Server68 нашла после boundary `11:48Z` десять строгих
измеримых cards: `6 <=300s`, `4 >300s`, max `443s`, delivery gaps `0`.

Нарушения: SAEZ `440s` и `354.133s`, OEJN `317s`, LEMD `443s`. Exact
request-to-event часть во всей выборке оставалась короткой (`3.459-11.543s`),
тогда как `source_first_seen -> request_created` вырос до `436.505s`.
Следовательно, удаление event-driven full-ladder дублей доказанно сохранило
writer topology, но само по себе не закрыло основной pre-request resource
tail. Natural acceptance ремонта классифицируется `CONTRADICTED`.

В том же свежем окне Server68 имел CPU PSI около `98%`, swap около `1.4 GiB`,
два memory-cgroup OOM, четыре failed units и disk projection до `92.892%` к
UTC rollover. Следующий offload запрещён до отдельного resource/disk/transfer
ремонта и нового natural proof.

## Backup и rollback

Backup:
`/opt/weather-hunt/backups/source-trigger-full-ladder-decouple-v1-20260829T114800Z`.

Rollback: восстановить два `/etc/systemd/system` unit, две release-копии и два
runtime manifests из backup, выполнить `systemctl daemon-reload`, затем
повторить identity/topology/health. Paper/runtime state из backup не
восстанавливать: ремонт его не менял.

## Safety

Model formulas, calibration, Transition V2, reached semantics, exact-next,
sizing, fees, TP, owners, positions, settlement и PnL не менялись. Live,
orders, risk и Telegram не включались и не менялись.
