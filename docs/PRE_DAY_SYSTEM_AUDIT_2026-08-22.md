# Polymeteo pre-day system audit — 2026-08-22

## Простой итог

Система подготовлена к следующему дню без изменения погодной формулы и без
добавления новых торговых фильтров. Удалять или отключать действующие слои по
этому аудиту не потребовалось: экономические лаборатории уже лишены права
создавать новые позиции, а наблюдательные слои дают разные необходимые части
доказательства.

Главный практический результат для будущих входов: свежий reached-переход
доходит до exact-next стакана и двух оценок Transition V2, размер позиции
проверяется по реальному минимуму площадки, комиссия учитывается, но ни один из
этих аналитических слоёв не может сам создать сделку.

## Git и runtime

- workspace: `/Users/mac/.codex/worktrees/bf2b/polymeteo`;
- branch: `codex/missed-ledger-projection-v1`;
- HEAD: `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`;
- большой согласованный dirty package сохранён; reset/checkout/stash/cleanup не
  применялись;
- Server68: `/opt/weather-hunt/new-chat`;
- Server174: `/opt/polymeteo_executor` и активный release
  `/opt/polymeteo_releases/current`.

## Что проверено по слоям

| Слой | Фактический результат | Решение |
|---|---|---|
| Source identity | runtime identity `PROVEN`; быстрый источник fail-closed при конфликте settlement station | оставить включённым |
| Reached → atomic | очередь пуста, естественные циклы успешны | оставить включённым |
| Terminal market topology | `119/119 PROVEN`; отсутствие несуществующей верхней корзины фиксируется явно, fallback запрещён | ремонт закрыт |
| Atomic → Transition V2 | exact generation/token/book передаются; последняя естественная серия карточек без failed stages | оставить включённым |
| FULL_CONTROL + SIMPLIFIED_SHADOW | `427` парных оценок; `854` вероятностных выхода | продолжать только shadow |
| Outcome labels | `199` размеченных переходов, `43` независимых station-day; `228` ещё ждут official outcome | не продвигать модель до независимых итогов |
| Canary 1 | `18/18` current-schema карточек PROVEN; `0` economic actions, `0` trading mutations | техническая приёмка закрыта |
| Incremental edge | природные KSEA/KATL `2/2`, всего `12` независимых validated station-day | наблюдать дальше |
| Economic ownership | arbiter: `3` сигнала, все `observation_only`; `new_economic_entries_enabled=false`; operator `new_actions=0` | дублирующих новых owners нет |
| Старые позиции | продолжают отдельный closeout; их PnL не складывается с Transition V2 | не удалять и не переписывать |

## Текущие результаты моделей

На одинаковых `199` переходах:

- FULL_CONTROL: Brier `0.117063`, log loss `0.385785`, диагностическая точность
  `0.839196`;
- SIMPLIFIED_SHADOW: Brier `0.119929`, log loss `0.393672`, диагностическая
  точность `0.834171`.

FULL пока немного лучше. Это исследовательский результат, а не доказательство
прибыли и не разрешение на экономическую активацию.

## Что намеренно не удалено

- `temperature_ladder_books` и другие причинные журналы: у них есть активные
  читатели и архивное назначение;
- старые paper-позиции: они нужны для честного closeout;
- FULL_CONTROL и SIMPLIFIED_SHADOW: это две оценки одного наблюдения, а не две
  складываемые стратегии;
- labs: их новые экономические входы уже выключены, а диагностические данные
  нужны для сравнения.

Отключать эти компоненты только ради уменьшения числа файлов было бы потерей
доказательств, а не упрощением архитектуры.

## Видимые хвосты

1. Edge Receipt показывает `21` уникальную ошибочную квитанцию. Они сведены к
   двум известным классам: старые неполные ZHHH atomic bundles и HKO до
   подтверждения нового source-day epoch. Paper-entry они не блокируют. Новых
   ZHHH ошибок после source repair не видно. HKO создаёт диагностический шум;
   правильная будущая правка — классифицировать ожидаемое подтверждение дня как
   `WAITING`, но не менять source contract и не переписывать старые receipts.
2. Server68 disk `84%`, свободно около `13 GiB`. Основной рост — активная книга
   текущего UTC-дня (`~7.5 GiB`). Она не является мусором: после закрытия дня
   существующий verified archive обязан сжать её с restore-проверкой. До
   rollover запас достаточен; удаление вручную запрещено.
3. Server174 unified runtime использует около одного CPU и `~0.88 GiB RSS`.
   Цикл непрерывно обходит 49 станций; failed units `0`, available RAM около
   `2.5 GiB`, swap около `96 MiB`. Свежего доказательства утечки или зависания
   нет, поэтому рестарт и изменение частоты не оправданы.
4. `228` Transition observations ждут official outcome. Это ожидание данных,
   а не техническая поломка.

## Server health

- Server68: failed units `0`, disk `84%`, available RAM `~2.9 GiB`, swap
  `~67 MiB`; compute sync `ok`, manifests/checksums/generation validated;
- Server174: failed units `0`, disk `65%`, available RAM `~2.5 GiB`, swap
  `~96 MiB`;
- live trading, real orders, production risk и Telegram decision influence
  выключены;
- Transition и edge observers имеют `paper_only=true`, `shadow_only=true`,
  `decision_influence=false`.

## Проверки

- focused pre-day suite: `145 passed`;
- runtime identity: `PROVEN`;
- topology: `119/119 PROVEN`;
- Canary 1: `PROVEN`, diagnostics `[]`, economic actions `0`;
- incremental edge natural canary: `2/2 VALIDATED`;
- failed systemd units: `0` на обоих серверах.

## Dale Proof

### PROVEN

- source identity и terminal topology исправлены и разделены границами;
- точный causal book доходит до Transition V2;
- две модели считаются на одной причинной строке;
- наблюдательные слои не меняют owner/position/risk/orders;
- новые ранние economic entries старых labs выключены;
- серверы работоспособны перед следующим днём.

### PARTIAL

- качество FULL выше SIMPLIFIED на текущей размеченной выборке, но этого ещё
  недостаточно для экономической активации;
- HKO ожидаемое состояние нового дня всё ещё отображается как RECEIPT_ERROR, а
  не WAITING;
- использование диска вернётся ниже warning только после естественного UTC
  rollover и verified archive.

### NO_EVIDENCE / UNPROVEN

- прибыльность Transition V2 после fees/slippage;
- устойчивость на требуемом числе независимых official closes;
- основание для гибрида FULL/SIMPLIFIED;
- необходимость менять CPU cadence Server174.

### CONTRADICTED

- что надо выключить наблюдательные слои, чтобы «упростить» систему;
- что текущие receipt errors блокируют paper lifecycle;
- что open mark, realized paper TP и official settlement можно складывать.

## План на следующий день

1. После UTC rollover проверить verified archive и возврат disk health ниже
   warning без ручного удаления.
2. Продолжать природный сбор reached → atomic → exact book → FULL/SIMPLIFIED.
3. Подтягивать только новые official outcomes; исторические решения не
   переписывать.
4. Отдельно показывать FULL и SIMPLIFIED на одних station-day и не складывать их
   как две стратегии.
5. Не менять формулу, bucket, threshold, sizing, TP или owner до следующей
   отдельной модельной boundary.

