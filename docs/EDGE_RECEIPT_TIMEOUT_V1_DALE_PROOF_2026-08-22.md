# Edge Receipt v1 — bounded timeout repair

Дата: 2026-08-22.

## Простой итог

Служба Edge Receipt периодически падала не из-за данных или торговой модели.
Рабочий процесс использует примерно `2.2 CPU-секунды`, но systemd ограничивал
его `CPUQuota=5%`. Поэтому нормальная работа растягивалась примерно до
`44–46` секунд и соревновалась с прежним `TimeoutStartSec=45`.

Исправлен только этот технический конфликт: тайм-аут увеличен до ограниченных
`90` секунд. Лимиты CPU и памяти не повышались.

## PROVEN

- До ремонта unit имел `CPUQuota=5%`, `MemoryMax=96M` и
  `TimeoutStartSec=45`; наблюдались успешные проходы вперемешку с timeout.
- Локальный drop-in содержит только `TimeoutStartSec=90`.
- После установки Server68 показывает:
  - `TimeoutStartUSec=1min 30s`;
  - `CPUQuotaPerSecUSec=50ms` — прежние `5%`;
  - `MemoryMax=100663296` — прежние `96 MiB`.
- Ручной canary завершился `Result=success`, `ExecMainStatus=0`.
- Следующий естественный запуск через существующий path/timer также завершился
  `Result=success`, `ExecMainStatus=0`.
- После canary нет failed units.
- Свежая квитанция сохраняет `decision_influence=false` и
  `fail_open_for_paper_entry=true`.

## Backup

Узкий backup до установки:

`/opt/weather-hunt/backups/server68-edge-receipt-timeout-v1-20260822T071733Z`

В нём сохранены исходный unit, `state.json`, `health.json` и `SHA256SUMS`.

## Runtime health

- Диск: `76%`, свободно `19G`.
- RAM: доступно около `2.4 GiB`.
- Swap: использовано около `75 MiB` из `2 GiB`.
- Failed units: `0` после canary.

## Safety

- Формула погоды, exact-next и bucket не менялись.
- Paper-entry, sizing, owner, replacement и TP не менялись.
- Действующая cohort и PnL accounting не менялись.
- Live trading, orders, risk и Telegram не включались.
- Ремонт не добавляет фильтр: ошибка receipt остаётся fail-open для paper.

## Tests

- Targeted scope: `22 passed`.
- Full project suite: `5986 passed, 29 skipped, 180 subtests`.

## Rollback

Удалить только
`/etc/systemd/system/weather-edge-receipt-v1.service.d/90-bounded-timeout.conf`,
выполнить `systemctl daemon-reload` и сверить, что effective timeout снова
`45s`. Backup выше позволяет проверить исходный unit и state. Rollback сейчас
не выполнялся, потому что оба canary зелёные.

## Verdict

`PROVEN` — узкий runtime-дефект timeout закрыт без изменения модели или
экономического поведения.
