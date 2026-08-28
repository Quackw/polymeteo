# Polymeteo Architecture Hygiene V1

`work/audit_architecture_hygiene_v1.py` is a read-only cross-host architecture
audit. It collects systemd, root-cron, runtime identity, filesystem metadata,
release roots and timer schedules from Server68 and Server174. It never calls a
systemd mutation command and never writes to either host.

Run the live audit from the canonical repository:

```bash
python3 -B work/audit_architecture_hygiene_v1.py --collect-live
```

The only writes are local, atomic report updates:

- `outputs/architecture_hygiene_v1/latest.json`
- `outputs/architecture_hygiene_v1/latest.md`

The JSON contains prioritized `RED`, `YELLOW` and `INFO` findings plus the
machine-readable dependency map:

`service/script -> reads -> writes -> starts -> depends_on`

## Severity contract

- `RED`: an observed ownership, lifecycle, generation or runtime-identity
  contract is broken.
- `YELLOW`: a risk is visible but a direct contract violation is not proven.
- `INFO`: registered safe complexity, such as a canonical cron fan-out.

The scanner deliberately does not repair findings. Each repair requires a
separate narrow task and new before/after evidence.

## Known limits

Static inspection cannot prove weather-source correctness, model correctness,
profitability, settlement semantics inside arbitrary Python, or a defect for
which the runtime retained no evidence. Mutable `latest.json` chains are
therefore `YELLOW` unless a concrete generation mismatch is observed.
