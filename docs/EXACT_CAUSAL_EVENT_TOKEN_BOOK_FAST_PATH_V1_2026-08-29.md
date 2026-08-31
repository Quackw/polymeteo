# Exact causal event → token → book fast path V1

Дата проверки: 2026-08-29  
Граница доказательства: `EXACT_CAUSAL_METAR_CLOCK_V1_20260829T074800Z` (`2026-08-29T07:48:00Z`)  
Вердикт узкого ремонта: **PROVEN**  
Общий fleet health: **RED по отдельной проблеме хранения, не по causal delivery**

## Результат

После границы получены три естественных reached-события с точным event/token и
неизменяемым стаканом. Все три уложились в обязательные 300 секунд:

| Station | Переход | source first seen → request | request → event/token | source first seen → book | Итог |
|---|---:|---:|---:|---:|---|
| LLBG | 32→33 | 93.638 s | 75.588 s | 168.194 s | PROVEN |
| LTAC | 20→21 | 114.960 s | 60.583 s | 175.047 s | exact capture PROVEN; card PARTIAL из-за отсутствующего model decision time |
| EDDM | 19→20 | 140.855 s | 40.229 s | 180.470 s | PROVEN |

Итоговая latency: `p50=175.047 s`, `p95≈179.928 s`, `max=180.470 s`.
Delivery gaps bridge/canary: `0/0`. Shared writers: `0`. Trading mutations: `0`.

До ремонта последняя исходная выборка содержала 23 причинно измеренные карточки,
из которых 9 превышали пять минут. Более поздняя диагностическая выборка до
финальной границы достигала 38 карточек и 21 нарушения. Эти старые случаи не
пересчитывались и сохранены только как диагностика.

## Где была задержка

Основная задержка была до создания request. Source trigger ожидал полный общий
цикл `weather-temperature-ladder-books`, хотя exact event/token можно было
разрешить сразу по конкретному reached. После первого ускорения обнаружилась
вторая точная причина: executor сохранял raw METAR, но `last_good_metar.obs_dt`
был `null`. Из-за этого реальное `DDHHMMZ` не использовалось как наблюдательный
час и источник ошибочно получал `source_first_seen_clock_invalid`.

Задержка после request не была главным дефектом: event/token/book обычно
занимали десятки секунд. Atomic worker иногда подхватывал request следующим
сериализованным поколением, но итоговая цепочка всё равно устойчиво уложилась в
SLA.

## Что изменено

- `work/bridge_station_max_jump_source_v1.py` — trigger claim может причинно
  переопределить устаревшую ladder-строку; сохранены прежние lock/state и
  единственный canonical request writer.
- `deploy/systemd/weather-source-first-seen-reached-trigger-v1.service` — сначала
  запускается узкий существующий bridge, затем неблокирующий полный ladder как
  fallback; глобальная частота timers не увеличена.
- `work/capture_station_max_jump_atomic_v1.py` — immutable stage timing для
  request/event/token/book.
- `core/transition_canary_readiness_v2.py` — stage latency и SLA видимы в card.
- `work/check_source_first_seen_reached_trigger_v1.py` — causal observed time
  восстанавливается из raw METAR `DDHHMMZ` только относительно доказанного
  first-seen; при отсутствии часов логика остаётся fail-closed.
- Добавлены regression-тесты и обновлены runtime identity/canonical manifests,
  freeze contract и forward boundary.

Торговая модель, Transition V2, reached semantics, exact-next, фильтры, sizing,
минимум `$1`, TP, owners, существующие позиции, PnL и settlement не менялись.
Live/orders/risk/Telegram не включались.

## Тесты и установка

- Полный suite: `6458 passed, 29 skipped, 182 subtests passed`.
- Focused после METAR clock repair: `97 passed`.
- Активный release Server68:
  `/opt/weather-hunt/releases/20260829T075000Z_exact_causal_metar_clock_boundary_v1`.
- Runtime code identity: `PROVEN`.
- Runtime topology до отдельного disk alarm: `123/123 PROVEN`, shared writers `0`.
- Paper-state hashes были зафиксированы до ремонта; технический canary их не
  изменил. Последующие изменения state происходили в штатных естественных
  paper/lifecycle циклах, а fast path сам сообщает `trading_mutations=0`.

## Отдельный текущий RED

На финальной проверке `polymeteo-deadman-68` честно поднял независимый hard
failure `disk_capacity_projected_critical`. Фактически диск занят на 77%, но три
журнала росли примерно на 834 MB/час; прогноз до следующей UTC-полуночи достиг
92.93%. Из-за monitor alarm runtime topology стал `NO_EVIDENCE`, а fleet health
— RED, хотя:

- exact source identities доказаны;
- supported routes не сломаны;
- broken station/event отсутствуют;
- delivery gaps остаются нулевыми;
- новый causal latency SLA выполнен.

Это нельзя исправлять ослаблением SLA или маскировкой health. Нужен отдельный
узкий ремонт штатной sealing/rotation трёх журналов. Он намеренно не смешан с
этой задачей.

Server68 во время серии ручных proof-запусков показывал load около `15.7`, RAM
available около `2.3 GB`, swap used около `844 MB`, disk 77%. Server174 executor
оставался active с `NRestarts=0`; его отдельный disk warning выше 80% также
существовал до этого ремонта.

## Git

- `3e6c87d6` — fast path и stage timing;
- `c35d05ee` — initial evidence boundary;
- `096da39e` — freeze registration;
- `644c5462` — raw METAR observation clock;
- `7d401c25` — новая честная forward boundary после clock repair.

