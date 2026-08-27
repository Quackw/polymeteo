# Transition Source Fleet Health V1 — 2026-08-27

## Причина

Предыдущий source-contract аудит доказал источник и station identity для всех
рынков, но не проверял последующую доставку в Transition V2. Из-за этого
статический список из трёх станций в trigger/bridge не противоречил зелёному
source-contract отчёту, хотя остальные Celsius NOAA рынки не могли создать
transition request.

## Ремонт контроля

Добавлен независимый read-only fleet-инвариант, который каждые пять минут
проверяет один и тот же market-day по всей цепочке:

`event contract -> exact source identity -> provider/unit route -> source bridge -> canary delivery -> runtime topology/identity`.

Он перечисляет каждый рынок и не позволяет скрыть отсутствие маршрута в общей
цифре покрытия. Настоящий delivery gap, недоказанная source identity, неверная
привязка bridge или сломанная runtime identity дают в отчёте `RED / BROKEN`.
Сама read-only служба при успешной публикации отчёта завершается штатно, чтобы
не создавать циклический topology RED из собственного сигнала. Известный,
явно перечисленный неподдерживаемый маршрут даёт `AMBER / NEEDS_COVERAGE`, а не
ложный `GREEN`.

## Реальный replay 2026-08-27

- рынков проверено: `49`;
- exact source identity: `49/49 PROVEN`;
- провайдеры: `47 NOAA_WRH / 1 WU / 1 HKO`;
- units: `38 C / 11 F`;
- NOAA_WRH Celsius с полным Transition V2 маршрутом: `36`;
- NOAA_WRH Fahrenheit явно неподдерживаемых этим Celsius bridge: `11`;
- WU/HKO отдельных observation-only маршрутов: `2`;
- bridge/canary delivery gaps: `0`;
- итог: `AMBER / NEEDS_COVERAGE`.

## Установка

- Git commit: `68486acf`;
- Server68 release:
  `/opt/weather-hunt/releases/20260827T1203Z_transition_source_fleet_health_v1`;
- timer: `weather-transition-source-fleet-health-v1.timer`, `enabled/active`,
  период пять минут;
- runtime topology: `121/121 PROVEN`;
- runtime identity: `445/445 PROVEN`;
- `systemctl --failed`: `0`;
- основной paper health: `NEEDS_EVIDENCE`, без `BROKEN`.

Ежедневный Polymeteo heartbeat обязан читать этот отчёт и не имеет права
называть fleet полностью готовым, пока статус не `GREEN`.

## Безопасность

Проверка только читает существующие contract/bridge/canary/topology/identity
артефакты и пишет собственный health-report. Model, probabilities, exact-next,
sizing, fees, TP, owners, positions, PnL, live, orders, risk и Telegram не
изменяются.

## Тесты

- профильные/closure/topology: `64 passed`;
- полный suite: `6305 passed, 29 skipped, 180 subtests passed`.
