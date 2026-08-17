# Polymeteo Product Read Model v1

This is the only supported read boundary for a future website and Telegram UI.
It is built from the canonical forward-only lifecycle and runtime proof outputs.
Consumers must not read strategy state files directly.

The contract deliberately keeps these economic lanes separate:

- official settlement;
- realized paper TP;
- open mark.

It never publishes a combined cross-strategy PnL. Profit stays `NO_EVIDENCE`
until the canonical lifecycle has at least 20 independent official closes, marks
itself proven, and reports a positive result after removing the largest winner.

The boundary is read-only. It cannot place orders, change risk, promote a model,
or send Telegram messages. Missing runtime proof is shown as `PARTIAL`; it is not
silently converted into a healthy status.

Default output: `outputs/product_read_model_v1/latest.json`.
