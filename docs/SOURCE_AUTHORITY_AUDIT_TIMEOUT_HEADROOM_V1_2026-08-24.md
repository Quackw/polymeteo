# Source Authority Audit Timeout Headroom v1 — 2026-08-24

## Простой итог

Узкий технический timeout paper-only аудита устранён без изменения модели,
корзин, входов или позиции. Служба сохраняет `CPUQuota=5%`, но получает
`TimeoutStartSec=180` вместо `90`.

## Причина

- Нормальный цикл использовал около `4.1–4.5 CPU seconds`.
- При `CPUQuota=5%` это превращалось примерно в `82–90 seconds` wall time.
- Старый `TimeoutStartSec=90` дважды остановил нормальную работу прямо на
  границе; следующие запуски с теми же данными завершались успешно.
- Это был scheduling headroom defect, а не ошибка weather/model logic.

## Repair

- Изменён только
  `deploy/systemd/weather-source-authority-audit-v1.service`.
- CPU, memory, private network и non-monetary ограничения сохранены.
- Добавлен regression assertion на bounded `TimeoutStartSec=180`.
- Обновлены canonical/runtime identity manifests.

## Проверки

- Targeted: `29 passed`.
- Full suite: `6121 passed`, `29 skipped`, `180 subtests passed`, failures `0`.
- Server canary: `Result=success`, `ExecMainStatus=0`, CPU `4.159316s`.
- Runtime identity: `229/229 PROVEN`.
- Runtime topology: `PROVEN`.
- `systemctl --failed`: empty.
- Server files match Git hashes:
  - unit `7da6b28a...d4553`;
  - canonical manifest `df257f4c...28605`;
  - identity manifest `a609bb57...03c7`.

Service health and evidence verdict are intentionally distinct. The service is
healthy, but its fresh report remains `BROKEN`: `8` current rows correctly flag
that an operational-only maximum controls the probability surface while the
settlement-station value differs. This pre-existing source-authority finding
was not hidden or weakened by the timeout repair and requires a separate
source-policy investigation.

## Safety

- Natural paper bridge: owner `1`, position `1`, new entries `0`, live order
  mutations `0` after repair.
- Existing LLBG position remains `PAPER_FILLED`; open mark, realized paper TP
  and official settlement are still absent and are not mixed.
- Formula, FULL/SIMPLIFIED, selector, sizing, TP, owner rules, cohort and PnL
  were not changed.
- Live/orders/risk/Telegram remain off.

## Backup / rollback

Backup:

`/opt/weather-hunt/backups/source-authority-audit-timeout-headroom-v1-20260824T155200Z/`

Rollback is restoration of the three backed-up files followed by
`systemctl daemon-reload`. Trading services were not restarted.
