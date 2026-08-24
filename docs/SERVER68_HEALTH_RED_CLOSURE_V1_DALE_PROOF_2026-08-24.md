# Server68 Health RED Closure v1 — Dale Proof — 2026-08-24

## Scope

Узко закрыты два RED Server68:

1. runtime hash mismatch для `core/weather_market_source_contract.py`;
2. несвежий `outputs/PAPER_EVIDENCE_HEALTH.json`.

Погодная модель, Transition V2, FULL/SIMPLIFIED, корзины, sizing, TP,
economic owner, позиции, cohort и PnL не менялись. Live, orders, risk и
Telegram остались выключены.

## RED 1 — stale runtime hash registry

### Evidence before repair

- Git HEAD: `35f0920573e321fd70f2806bc218dffacf71c7f0`.
- Git/source SHA256 `core/weather_market_source_contract.py`:
  `73f27735bdb5e575cafcdbac3ccccdb434774f5a9ff2158c463fa644d3e18896`.
- Server68 source SHA256: тот же `73f277...e18896`.
- Runtime consumer: `work/capture_temperature_ladder_books.py`; unit
  `weather-temperature-ladder-books.service` успешно импортировал и использовал
  текущий server source после его установки.
- Manifest содержал старый SHA256:
  `098a791cb6a032a403d5592e5c96fd5907fac8c1437b57fcb87f2e18ed82dc07`.

Следовательно, расходился только frozen registry; Git, Server68 и реально
используемый runtime source совпадали.

### Repair

- Перед изменением создан узкий backup:
  `/opt/weather-hunt/backups/server68-health-red-closure-v1-20260824T0940Z/`.
- Актуальный hash зарегистрирован штатным
  `work/reconcile_runtime_hash_manifests.py` по свежему identity audit.
- Manifest не заменялся старой локальной копией.
- Локальный и server manifest после repair byte-identical; SHA256 обоих:
  `659afd7e2463342fbb52774c012b97b72eb015ecbfcb58ad71b9687e203ffee1`.

### Proof after repair

- `weather_market_source_contract.py`:
  `Git = Server68 = runtime = registered = 73f277...e18896`.
- Fresh runtime identity audit: `PROVEN`, `215/215` entries.

Verdict: `PROVEN`.

## RED 2 — stale paper evidence health report

### Root cause

`weather-paper-evidence-health.timer` продолжал запускать producer. Однако
`weather-paper-evidence-health.service` сначала выполняет topology audit, затем
runtime identity audit и только после этого строит health report. Identity
audit завершался с exit `1` из-за stale hash registry, поэтому builder не
достигался и последний успешный report старел.

Это не был сломанный timer и не зависший builder. Несвежий report был вторичным
следствием первого RED.

### Repair and natural regeneration

- Timestamp вручную не менялся и фиктивный report не создавался.
- После registry repair запущен штатный systemd producer.
- Промежуточный topology capture честно поймал временный ledger timeout;
  после следующего естественного успешного ledger run producer выполнен снова.
- Свежий report сформирован самим service в
  `2026-08-24T09:43:23.399190+00:00`.

### Proof after repair

- `weather-paper-evidence-health.service`: `Result=success`, exit `0`.
- `weather-hunt-healthcheck.service`: `Result=success`, exit `0`.
- `weather-canonical-event-ledger-v1.service`: последний результат `success`.
- `systemctl --failed`: пусто.
- Fresh report: `21 PROVEN`, `16 NO_EVIDENCE`, `0 BROKEN/RED`.

Общий статус остаётся `NEEDS_EVIDENCE`, а не искусственно `GREEN`: это
ожидаемые исследовательские пробелы и storage warning, но целевые RED отсутствуют.

Verdict: `PROVEN` для двух заданных RED.

## Tests

- Targeted runtime identity / reconciler / source contract / health:
  `73 passed`.
- Full suite: `6091 passed`, `29 skipped`, `180 subtests passed`, failures `0`.

## Separate diagnostics — not repaired here

### `source_first_seen_at`

Strict post-boundary natural acceptance остаётся `0/2`: после последних
source-trigger/claim boundaries ещё нет двух независимых полных station-day.
Это forward evidence gap, не причина двух health RED. Код в этом repair не
менялся.

### Repeated generations

Новые ladder capture generations каждые пять минут являются ожидаемым refresh.
Но отсутствие лишнего повторного atomic package для одного и того же exact
reached transition в этом health repair отдельно не доказано. Это отдельный
identity/dedup audit; никаких исправлений или предположительного collapse здесь
не делалось.

## Rollback

При регрессии восстановить только server manifest из narrow backup, повторно
запустить runtime identity audit и штатный health producer. Runtime code и
systemd units данным repair не менялись.

## Final verdict

`PROVEN` — оба заданных RED устранены по первопричине. Глобальный health честно
остаётся `NEEDS_EVIDENCE`, потому что исследовательские NO_EVIDENCE не относятся
к аварии и не должны маскироваться.
