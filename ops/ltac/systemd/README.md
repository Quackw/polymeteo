# Развёртывание отдельной LTAC-модели

Этот набор служб является необязательным исследовательским контуром Анкары.
Обычные авиационные наблюдения LTAC продолжают работать без него. Не включайте
таймеры, пока на сервере нет отдельного окружения `.venv-ltac` и не пройден
ручной цикл проверки.

1. Канонический каталог сервера: `/opt/weather-hunt/new-chat`.
2. При необходимости создайте `/etc/default/polymeteo-ltac` только для
   несекретных параметров источника. Секреты должны оставаться в защищённом
   окружении сервера.
3. До установки служб выполните:
   - `/opt/weather-hunt/new-chat/scripts/ltac_run_with_venv.sh /opt/weather-hunt/new-chat/scripts/ltac_forecast_cycle.py`
   - проверьте свежий `/opt/weather-hunt/new-chat/data/live/ltac_published_result.json`
4. Скопируйте unit-файлы в `/etc/systemd/system/` и выполните
   `systemctl daemon-reload`.
5. Включите таймеры только после успешной ручной проверки:
   - `sudo systemctl enable --now ltac-nowcast.timer`
   - `sudo systemctl enable --now ltac-closeout.timer`
   - `sudo systemctl enable --now ltac-healthcheck.timer`
6. Проверка:
   - `systemctl list-timers | grep ltac`
   - `systemctl status ltac-nowcast.service`
   - `systemctl status ltac-healthcheck.service`
   - `/opt/weather-hunt/new-chat/scripts/ltac_run_with_venv.sh /opt/weather-hunt/new-chat/scripts/ltac_operational_verification.py`
   - `cat /opt/weather-hunt/new-chat/reports/operational/ltac_operational_verification.md`
   - `cat /opt/weather-hunt/new-chat/reports/operational/ltac_service_health.md`

Notes:
- These timers use `Europe/Istanbul` explicitly for the checkpoint schedule.
- `ltac-nowcast.service` restarts on failure.
- `ltac-healthcheck.service` does not restart the job itself; it raises a non-zero exit and writes alerts, so systemd or external monitoring can react.
- The canonical published LTAC machine-readable result is `/opt/weather-hunt/new-chat/data/live/ltac_published_result.json`.
- `ltac_publish_history.csv` is the append-only operational publish ledger; use it to distinguish fresh publishes from blocked/status-only runs.
- Отсутствующий файл должен отображаться как `invalid/latest_missing`, а не
  подменяться старым результатом. Это состояние отдельной модели, а не отказ
  обычных погодных наблюдений Анкары.
