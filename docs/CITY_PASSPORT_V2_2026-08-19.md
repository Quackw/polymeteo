# City Passport v2 — read-only causal context

## Простой итог

City Passport v2 даёт каждой активной station-city обязательную карточку
контекста, но не является моделью и не получает торговых полномочий. Карточка
записывается в causal snapshot только после того, как weather/market atomic
snapshot уже построен. Валидатор входа её не читает.

Поэтому v2 не меняет вход, выход, корзину, gate, sizing, cohort или PnL. Он
делает явным, что система знает о городе и чего она пока не знает.

## Coverage contract

- Active identity source: непустые уникальные `station_icao` из
  `docs/control_cases/city_dna_audit_v1.json`.
- Group-level PSF rows без station identity не считаются городами.
- Первый воспроизводимый build: `50/50` station-city passports,
  `14/14` обязательных claim-блоков в каждой карточке.
- У каждого claim есть `value`, `evidence_grade`, `provenance` и `rationale`.
- Допустимые grades: `PROVEN`, `PARTIAL`, `NO_EVIDENCE`, `CONTRADICTED`.
- Отсутствующий факт не выводится из названия региона или здравого смысла:
  он остаётся `value=null`, `NO_EVIDENCE`.

Обязательные claims: settlement station/source identity, geography, elevation,
sea/continental/mountain exposure, timezone, C/F market unit, bucket rules,
typical heating, peak window, weather regimes, source quality/lag, historical
reversals, historical reached-next и station-to-market lag.

## Evidence currently reused

- settlement identity and bucket semantics:
  `core/market_source_passports.py`;
- timezone and native/market unit: `work/wu_registry.py`,
  `core/peak_timing_advisory.py`, `work/temperature_units.py`;
- official-clean peak profiles and five deep city passports:
  `config/peak_timing_profiles.json`;
- city pattern repeatability and PSF evidence:
  `docs/control_cases/city_dna_audit_v1.json`;
- expected source/model roles: `forecast/source_passports.py`.

City DNA `PROVEN` означает только повторяемость документированного паттерна, не
прибыльность города. Watch scenarios не становятся доказанными режимами. Peak
timing не доказывает типичный прогрев. Exact latency, reached-next, elevation и
terrain остаются `NO_EVIDENCE` до появления прямого доказательства.

## Causal attachment and safety

`work/capture_station_max_jump_atomic_v1.py` добавляет
`city_passport_v2_context` после возврата atomic snapshot builder. Существующий
`validate_atomic()` этот ключ не читает. Missing/malformed input создаёт полную
fallback-card с `NO_EVIDENCE` и не меняет capture verdict.

Frozen safety запрещает влияние на decision, bucket selection, gates, sizing,
cohort и PnL. Monetary permission, orders, Telegram, live и risk изменения
false. Official settlement, realized paper TP и open mark не являются полями
паспорта и остаются раздельными. Паспорт не входит в economic dedup и не делает
overlapping strategies аддитивными.

## Runtime shape

`weather-city-passport-v2.service` — offline bounded oneshot:
`PrivateNetwork=true`, `CPUQuota=2%`, `MemoryMax=64M`. Path обновляет отчёт при
изменении evidence inputs; daily timer — только backstop. Station-jump atomic
service читает отчёт read-only. Отчёт намеренно не является systemd condition,
поэтому его отсутствие не блокирует действующую cohort.

Activation boundary для decision behavior не создаётся, потому что decision
behavior отсутствует. Любое будущее использование city fields для bucket,
gate, sizing или cohort обязано стать отдельной forward-only моделью со своей
activation boundary и независимым profit proof.

## Closure proof

- Full local suite: `6096 passed, 29 skipped, 0 failed`, `180 subtests passed`.
- Server canary: 50/50 cards, all required claims present, service exit 0.
- Runtime identity: `354/354 PROVEN`.
- Runtime topology: `101/101 PROVEN`; no failed-last-run unit, hash mismatch or
  shared write target.
- Natural post-deploy causal receipts: `LTAC|2026-08-19` and
  `OEJN|2026-08-19`, both passport context `RECORDED`, atomic status `PROVEN`,
  empty reasons, decision influence false.
- Product profitability remains `NO_EVIDENCE`; this context layer creates no
  new PnL claim.
