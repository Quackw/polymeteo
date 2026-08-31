# Server68 Runtime Health Manifest Reconcile V1 — Dale Proof

## Простой итог

Три failed-unit были одним каскадом, а не тремя независимыми авариями:
устаревший runtime identity делал `weather-paper-evidence-health` красным,
из-за этого `PAPER_EVIDENCE_HEALTH.json` не обновлялся, после чего freshness
guard и dead-man честно сообщали о старом файле.

Модель, источники погоды и торговая логика не менялись.

## До ремонта

- Runtime code identity: `183/203 PROVEN`, 20 расхождений.
- Runtime topology: 9 hash mismatch, 3 not registered.
- `PAPER_EVIDENCE_HEALTH.json` был старше шести часов.
- Failed units: paper evidence health, freshness healthcheck и dead-man.

## Ремонт

- В source tree Server68 возвращена исходная копия уже установленного Edge
  path-unit; её hash совпал с `/etc/systemd/system`:
  `b1558025e898ce063df0956b67b39f7dc6ee80035ac8e9692dbd9e70e6c0860f`.
- Fresh audit доказал 19 случаев `source_sha256 == installed_sha256`; только
  эти значения перенесены в server-specific identity manifest.
- Canonical manifest обновлён по свежей topology: 8 hash mismatch устранены,
  3 реально работающих entrypoint зарегистрированы.
- Добавлена строгая сверка пересечения двух манифестов. Одиннадцать общих
  путей приняты только при совпадении свежего source, installed и identity.
- Хеш canonical manifest рекурсивно зафиксирован в identity manifest.

## После ремонта

- Runtime code identity: `203/203 PROVEN`.
- Runtime topology: `118 matched`, `0 hash mismatch`, `0 not registered`;
  общий статус `NO_EVIDENCE`, потому что остаются две исследовательские роли
  без полного доказательства, но `BROKEN=0`.
- Paper evidence health: `NEEDS_EVIDENCE`, `BROKEN=0`, 15 исследовательских
  пробелов сохранены и не скрыты.
- Freshness healthcheck: `Result=success`, exit `0`.
- Dead-man: два последовательных успешных цикла, `alert_open=false`, active
  incidents `0`.
- Failed units: `0`.

## Tests

- Reconcile/runtime closure targeted: `12 passed`.
- Edge + settlement + manifest targeted before final suite: `25 passed`.
- Final full suite: `6027 passed, 29 skipped, 180 subtests`.

## Boundary and rollback

- Boundary:
  `server68-health-manifest-reconcile-v1-20260822T174101Z`.
- Backup:
  `/opt/weather-hunt/backups/health-manifest-reconcile-v1-20260822T173815Z`.
- Rollback restores the two saved server manifests. The restored source copy of
  the Edge path may remain: it is byte-identical to the installed unit and has
  no runtime authority by itself.

## Safety

- No trading service was restarted.
- Formula, FULL/SIMPLIFIED, probabilities, bucket, thresholds, sizing, TP,
  owner, positions, cohort and PnL were unchanged.
- Live/orders/risk/Telegram remain off.

## Verdict

`PROVEN` for the scoped Server68 health-manifest reconciliation. Research
`NO_EVIDENCE` remains visible and is not converted into success.
