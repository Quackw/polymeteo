# Polymeteo — canonical handoff for the next chat

Дата среза: `2026-08-19`, Europe/Kiev.

Этот документ нужно прочитать **полностью до любых действий**. Затем проверить
свежий Git/runtime-контекст. Не повторять уже закрытые ремонты без нового
противоречащего доказательства.

## 1. Как общаться и вести проект

- Пользователь — не внешний аудитор, а владелец проекта и постоянный технический
  партнёр. Общаться тепло, прямо и по-русски, без холодного бюрократического тона.
- Сначала объяснять простыми словами: что имеем, где теряем вход/выход/прибыль,
  что доказано и что делаем дальше. После этого приводить технические детали.
- Пользователь не обязан помнить внутренние имена сервисов и файлов. Агент сам
  ведёт техническую нить, проверяет контекст и предлагает безопасный следующий
  шаг.
- Не обещать прибыль и не успокаивать выдумками. Разделять:
  `PROVEN`, `PARTIAL`, `NO_EVIDENCE/UNPROVEN`, `CONTRADICTED`.
- Переводить эти статусы на обычный язык. Например, `PROVEN runtime` не означает
  `PROVEN profitability`.
- Не измерять успех количеством кода. Главный критерий — появились ли честные,
  причинные, исполнимые сделки и независимый положительный результат.
- Если безопасный технический ремонт очевиден и входит в задачу — брать в работу,
  проверять тестами и Dale Proof. Не заставлять пользователя выбирать между
  десятком внутренних вариантов.
- Не ослаблять защиту вслепую и не строить систему, которая только отказывает.
  Разделять настоящий safety block и нелогичный lifecycle/identity разрыв.
- Live trading, реальные orders, risk automation и Telegram остаются выключены,
  пока пользователь отдельно и явно не разрешит следующий этап.

Удобный формат короткого отчёта:

`что имеем → где теряем → что исправляем → что ждём → когда можно делать вывод о прибыли`.

## 2. Правила доказательства и экономики

- Official settlement, realized paper TP и open mark всегда показывать отдельно.
- Не складывать overlapping strategies. Одна `station/date/token` может
  присутствовать в нескольких исследовательских линиях.
- Для экономического риска действует один owner на `station|local_date`.
- В любом PnL показывать вложенный капитал, число закрытий, результат без
  крупнейшего winner и winner concentration.
- График Polymarket постфактум не доказывает сделку. Нужны timestamped bid/ask,
  depth, minimum order, `$1 VWAP` или adaptive minimum-shares sizing, fees,
  spread/slippage и causal snapshot до движения.
- Settlement-authority определяет корзину и официальный исход. Быстрые источники
  помогают увидеть движение, но не могут молча заменить settlement station.
- Проверять station mapping, local date, unit C/F, bucket interval, event/token
  identity и generation identity.
- При локальном конфликте источника — quarantine затронутого station-day, а не
  глобальная остановка проекта.
- Новая модель/формула получает новую activation boundary и forward-only cohort.
  Нельзя менять формулу внутри чистой когорты задним числом.

## 3. PSF-протокол

Для каждого скрина обязательно отвечать:

1. Что произошло по времени, температуре и корзинам.
2. Увидела ли это система причинно, до движения.
3. Был ли вход исполним по реальному стакану.
4. Почему позиция была создана или пропущена.
5. Повторяется ли ошибка или это единичный случай.
6. Что сохраняется в cumulative learning/control cases.

Нельзя считать красивый поздний spike доказательством edge. Особое внимание:

- достигнутая дешёвая корзина;
- exact-next переход;
- ложное охлаждение и повторный прогрев;
- переворот лидера;
- station-to-market lag;
- сохранение большого движения через TP25/50/90;
- replacement после инвалидирования прежней корзины.

## 4. Точный Git-контекст на момент handoff

- Рабочая директория: `/Users/mac/.codex/worktrees/0145/polymeteo`.
- Ветка: `codex/cycle5-evidence-closure`.
- Runtime repair package baseline: commit
  `d979f70f822d1aaacc39302152e7579bc88ce37f`. Свежий `HEAD` и
  `git status --short` всегда перепроверять: после runtime closure может
  быть отдельный docs-only commit.
- Большой согласованный пакет ремонтов, документации,
  systemd units, тестов и PSF control cases за 18–19 августа сохранён в
  указанном commit; не откатывать его.
- Не выполнять `reset`, `checkout --`, массовое удаление или механическое
  «очищение» дерева. Сначала `git status --short`, `git diff --check` и
  предметная классификация tracked/untracked файлов.
- Не заявлять, что изменения закоммичены или опубликованы: на этом срезе они
  находятся поверх указанного `HEAD`.

Последний полный локальный suite после итоговой topology-коррекции:

- `6084 passed`
- `29 skipped`
- `0 failed`
- `180 subtests passed`
- `git diff --check` clean

Перед новым изменением не обязательно повторять full suite без причины, но после
существенного пакета нужен targeted proof, затем полный suite пропорционально
риску.

## 5. Server68 — актуальный runtime

- Актуальный исследовательский runtime: `server68`, host `68.183.9.4`.
- Runtime root: `/opt/weather-hunt/new-chat`.
- Mutable state: `/opt/weather-hunt/state/server68/` с compatibility symlinks
  для старых rollback-путей.
- Старые инструкции могут ссылаться на VPS 174. Не использовать его PnL как
  текущий без отдельной проверки роли сервера и generation identity.
- На последнем доказанном срезе:
  - runtime topology `100/100 PROVEN`;
  - runtime code identity `PROVEN`;
  - failed units `0`;
  - root disk около `69% used`, примерно `24 GiB free`;
  - RAM available около `2.5 GiB`;
  - gate/product canaries завершались success/exit 0.
- Ночной archive rollover усилен bounded retries `00:40` и `01:10 UTC` после
  основного `00:10 UTC`, чтобы minimum-age guard не оставлял книги расти до
  следующего далёкого прохода.
- Любая server mutation: verify orientation → narrow backup → canary → hashes →
  service/timer/result → disk/RAM/swap/OOM → rollback path.
- Не повышать ресурсы вместо исправления причины.

## 6. Что уже закрыто и не нужно переделывать

### Прогрев и скорость

- Прогрев больше не сводится только к последнему WU-снимку.
- Causal transaction orchestrator ищет точный heating epoch по station
  observation, использует bounded pending/retry и инкрементальные journals.
- Weather wakeups не перечитывают без необходимости большие settlement/atomic
  файлы.
- Server hot path был около `3.7–4.2 s`, steady CPU work около `0.43 CPU-s`.
- Adaptive sizing разрешает выполнить minimum shares до cap `$5.25`, но только
  после существующего причинного выбора корзины. Дешёвая цена сама по себе не
  создаёт вход.

### Lifecycle и replacement

- Разделены `target reached` и физическая `target invalidation`.
- Добавлены generic invalidated-target reopen и HKO replacement mechanics.
- Replacement не выбирает корзину самостоятельно: нужен новый post-boundary
  exact-next signal, тот же heating epoch, remaining heat и исполнимый стакан.
- Late overshoot/reopen проверяется forward-only; исторические Варшава, Лондон,
  Гонконг не backfill-ятся как прибыль.

### Один экономический owner

- `paper_exposure_conflict_gate_v1` закрывает противоположные и дублирующие
  paper-позиции разных стратегий на одном station-day.
- Activation boundary server68:
  `2026-08-19T05:10:07.895189+00:00`.
- Baseline: 68 open rows, 53 station-day owners, 15 старых пересечений сохранены
  как baseline без переписывания истории и без backfill PnL.
- Duplicate token+side остаётся shadow.
- Opposite side same bucket остаётся shadow.
- Другая корзина требует canonical replacement lifecycle.
- Product read model не строится без `PROVEN` conflict boundary.

### Источники и архив

- WU intraday envelope увеличен `8 → 12`, decision-relevant station-days идут
  первыми.
- Источник, observation age, fallback API и settlement authority показываются
  раздельно. Локальная деградация не маскируется зелёным процессом и не выдаётся
  за глобальную аварию.
- AVWX/CheckWX redundancy на последней проверке была degraded, но core path был
  healthy. Это наблюдаемое состояние, а не разрешение подменять authority.
- Disk-pressure от архивов устранён timing-ремонтом, не увеличением лимитов.

### Архитектурная чистота

- Runtime mutable state отделён от release tree.
- Canonical/runtime identity manifests обновлены.
- Topology audit понимает systemd `ExecStart=` reset semantics и больше не
  считает отменённые drop-in команды активными.
- Старый неработающий `polymeteo-b05-narrow-shadow` retired; история сохранена.
- WeatherBuck не считается частью основной прибыльной цепочки. Его история
  сохранена как research, сырой overlapping PnL не складывается с текущими
  циклами.

## 7. Текущая торговая картина

- Система paper/shadow работает и движения уже захватывала.
- Были причинные захваты и TP-наблюдения, но это не равно доказанной устойчивой
  прибыли.
- Profitability на текущем handoff: `UNPROVEN`.
- Для разговора о live нужны независимые post-boundary closes, положительный
  net результат после исполнения/fees/slippage, результат без крупнейшего
  winner и отсутствие недоказанных lifecycle/identity пробелов.
- Реальные деньги сейчас не включать.

## 8. Паспорта городов — точка, на которой остановился разговор

Пользователь сформулировал ключевую цель: перед оценкой сделки система должна
понимать, **что это вообще за город**, а не относиться ко всем станциям одинаково.

Уже создан read-only `City DNA audit v1`:

- 53 city identities;
- 114 PSF control cases;
- 12 `PROVEN` по повторяемости документированного паттерна;
- 40 `PARTIAL`;
- 1 `NO_EVIDENCE`;
- классы: 1 EDGE, 1 PROBLEM_EDGE_NOT_CONVERTED, 10 PROBLEM, 17 NOISY,
  20 BASE и 4 NO_EVIDENCE.

Важно: `PROVEN city pattern` не означает доказанную прибыль города.

Текущие контрольные роли:

- Istanbul/LTFM — лучший captured-control: есть причинно исполнимый паттерн,
  но также был пропуск и lifecycle gap.
- Panama/MPMG — повторяемый executable conversion loss: движение видно, но
  historically не превращалось в полный lifecycle.
- Guangzhou/ZGGG — noisy control: красивую волатильность нельзя автоматически
  считать edge.

Паспорт должен состоять из трёх слоёв:

1. **Физический**: settlement station, география, высота, море/континент/горы,
   городская застройка, timezone, solar timing, влажность, бриз, туман, муссон,
   грозы, unit и bucket rules.
2. **Исторический погодный/поведенческий**: окно пика и его разброс, false peak,
   повторный прогрев, вероятность ещё одного градуса, reached-vs-next,
   характер охлаждения и late reopen.
3. **Рыночный**: liquidity, spread, depth, minimum shares, station-to-market
   lag, leader reversals, скорость исчезновения дешёвой цены, TP25/50/90.

Главное ограничение: passport v1 остаётся **объясняющим контекстом**, а не новым
фильтром. Он не может сам открыть, запретить или увеличить сделку. PSF-скрины
имеют selection bias; частоты нужно считать по полному архиву, включая скучные
дни.

## 9. Следующий правильный этап

Status update: City Passport v2 закрыт как обязательный read-only
causal context для 50/50 station cities. Contract, builder, causal attachment,
bounded offline systemd shape и non-influence tests находятся в согласованном
dirty package. Full suite: `6096 passed, 29 skipped, 0 failed`, плюс 180
subtests. Server68 identity `354/354 PROVEN`, topology `101/101 PROVEN`; два
естественных causal context (`LTAC`, `OEJN`) записаны без изменения atomic
verdict. Profitability остаётся `NO_EVIDENCE`. См.
`docs/CITY_PASSPORT_V2_2026-08-19.md` и верх `HANDOFF_CURRENT.md`.

Начать `City Passport v2` как обязательную read-only карточку понимания каждого
города, без изменения Cycle/formula и без decision influence.

Первый проход для всех активных городов должен фиксировать:

- точную settlement station и отличие от центра города;
- timezone, C/F и bucket rules;
- географию/высоту/морское или континентальное влияние;
- типичный heating curve и peak window;
- характерные погодные режимы и возможный restart heating;
- качество, freshness и задержку источников;
- историю reversals, reached-next transitions и station-to-market lag;
- sample size и evidence grade для каждого утверждения;
- явное `UNKNOWN`, если доказательств нет.

После общего базового прохода углубить один общий forward-only контракт на
Istanbul, Panama и Guangzhou. Городские признаки сначала только записываются в
causal snapshot. Они не меняют selector, sizing или execution.

Нельзя делать:

- отдельную подогнанную формулу на каждый город по старым winners;
- считать PSF frequency по выбранным интересным скринам настоящей частотой;
- автоматически блокировать вход из-за общего ярлыка `NOISY`;
- автоматически повышать размер из-за ярлыка `EDGE`;
- смешивать Passport v2 с текущей post-boundary cohort задним числом.

Когда конкретная городская особенность повторится на независимых днях, она
получает отдельную гипотезу, activation boundary и forward paper/shadow cohort.

## 10. Первый безопасный шаг нового чата

1. Полностью прочитать этот файл и свежий `docs/HANDOFF_CURRENT.md`.
2. Проверить `git status --short`, branch и `HEAD`; не чистить дерево.
3. Проверить свежий server68 orientation/identity/health read-only, если задача
   касается runtime.
4. Сверить, не появились ли post-boundary conflict decisions или новые official
   closes; не смешивать их с baseline.
5. Если пользователь подтверждает работу над паспортами — сначала оформить
   точный data/evidence contract Passport v2 и проверить, какие поля уже есть в
   registry/history, не создавая дублирующую подсистему.

Shenzhen19 repair **активирован на Server68**. Technical boundary:
`2026-08-19T08:41:44+00:00`; backup:
`/opt/weather-hunt/backups/shenzhen-row-quarantine-20260819T083517Z/`.
Два последовательных real-payload canary доказали row quarantine и monotonic
35C high-water; causal/conflict services exit 0, runtime identity `354/354
PROVEN`, topology `PROVEN`, failed units 0. Existing NO35 сохранён с
исходным входом и не переписан. Future exact-NO guard и
`BLOCKED_PROPOSAL` accounting доказаны. Не повторять repair без
свежего противоречащего сигнала. Existing NO35/YES30/NO29 не переписывать;
official settlement, realized paper TP и open mark не смешивать.

## 11. Что потребуется для реальной торговли позже

- 20–30 независимых полностью закрытых и причинно исполнимых сделок после
  релевантной activation boundary;
- net PnL после fees/slippage, результат без крупнейшего winner;
- единый end-to-end lifecycle station → heating → bucket → book → fill → TP →
  settlement;
- отдельный live execution process, idempotency, partial-fill/cancel handling,
  kill switch и строгие risk limits;
- отдельный ограниченный wallet/API account и явное разрешение пользователя.

До этого — только paper/shadow.
