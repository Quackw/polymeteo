# Monitoring Runtime Outputs

This directory is used by the live bot and nightly/operator checks for generated status files.

Generated files such as `live_status.csv`, `live_status.json`, `nightly_status.csv`,
`nightly_status.json`, and `summary.md` are intentionally ignored by Git. They change during
normal runtime and should not be treated as source code or stable configuration.

Keep durable monitoring logic in code modules and scripts; keep live status artifacts local.
