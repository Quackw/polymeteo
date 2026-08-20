# Server68 health identity tail closure — 2026-08-20

## Итог

Два старых health-хвоста закрыты узким обновлением деклараций identity. Три
актуальные Edge Receipt копии уже совпадали между release и установленным
runtime, но manifests содержали их прежние SHA-256. Код, systemd units,
торговая модель и mutable state не заменялись.

## Изменение

В `runtime_canonical_entrypoints_manifest.json` и
`runtime_code_identity_manifest.json` обновлены только три ожидаемых хеша:

- `deploy/systemd/weather-edge-receipt-v1.path`;
- `deploy/systemd/weather-edge-receipt-v1.service`;
- `work/build_edge_receipt_v1.py`.

Новый canonical-manifest hash также зафиксирован в identity manifest.

## Runtime proof

- Backup:
  `/opt/weather-hunt/backups/health-identity-tail-20260820T1201Z`.
- Два последовательных canary:
  `weather-paper-evidence-health`, `weather-hunt-healthcheck` и
  `polymeteo-deadman-68` — result success, exit0, restarts0.
- Runtime identity: `PROVEN 386/386`.
- Topology: `NO_EVIDENCE`, а не `BROKEN`; canonical hash mismatch `0`.
  Четыре `NO_EVIDENCE` относятся к отсутствующим наблюдениям/24h history и не
  являются runtime corruption.
- `PAPER_EVIDENCE_HEALTH.json` снова формируется свежим.
- Failed systemd units после второго canary: `0`.
- Single-owner state SHA перед и после canary не изменился:
  `aaed080f2c280838bfd19fe227afbe613b0a6115949fb09ba8583eb98bb402c5`.
  Proposal board обновился своим обычным таймером; health-сервисы не имеют к
  нему write-доступа.
- После canary: RAM available около2.6GiB, swap61MiB, disk77% (18GiB free).

## Tests and safety

- Targeted local tests: `24 passed`.
- `git diff --check` clean.
- Formula, selector, filters, sizing, owner, positions, TP и cohorts не
  менялись. Live/orders/risk/Telegram выключены.

## Rollback

Вернуть только два manifest из backup и повторно запустить identity audit.
Edge code/units и mutable paper state не откатывать.
