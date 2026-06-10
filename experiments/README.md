# Experiments

This directory holds non-production implementation modules that are kept for
research, pilot, or legacy analysis value.

Cleanup rules:

- Keep root compatibility wrappers when an old import path is still referenced.
- Do not wire modules here into runners, systemd, Telegram, or live paths without
  promoting them through tests and `docs/script-catalog.md` / `docs/module-status.md`.
- Treat files here as report-only unless a later migration explicitly changes
  their status.

Current structured experiments:

- `project_night_evidence_autopilot.py` and `night_evidence_autopilot/`:
  shadow-only nightly evidence pack and helpers. The root
  `project_night_evidence_autopilot.py` wrapper is retained for compatibility.
