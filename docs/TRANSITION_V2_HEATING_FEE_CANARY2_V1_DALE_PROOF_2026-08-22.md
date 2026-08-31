# Transition V2 explicit heating/fee + isolated Canary 2 v1 — Dale Proof

## Scope

Проверяются три технических утверждения:

1. явное подтверждение прогрева теперь имеет причинную квитанцию;
2. комиссия может быть записана forward-only без backfill;
3. полный paper lifecycle механически проходит в изолированной Canary 2.

Ни один пункт не предоставляет право экономического входа или активации.

## PROVEN

### Explicit heating receipt

`core/transition_weather_decision_v2.py` сохраняет:

- `probability_output_id`;
- `generation_id`;
- `reached_event_id`;
- `dataset_row_id`;
- observed/decision clocks;
- `derived_from_clock_or_forecast_only=false`;
- `decision_influence=false`.

`core/transition_canary_readiness_v2.py` принимает heating только если вся эта
identity совпадает с тем же Transition receipt, exact-next и atomic generation.
Отсутствие или несовпадение остаётся `NO_EVIDENCE`; прогноз и достигнутый
градус не подменяют подтверждение прогрева.

### Forward-only fee observation

`config/transition_v2_execution_observation_v1.json` заморожен с cutoff
`2026-08-22T06:08:11Z`, fee rate `0.05` и provenance из существующего
`station_jump_transition_lifecycle_v1.exit.fee_rate`.

Комиссия вычисляется из причинных shares и average ask. Если стакан старше
cutoff, результат — `FEE_CONTRACT_POSTDATES_BOOK`, а не исторический backfill.
Value thresholds намеренно остаются undefined.

### Isolated Canary 2

Два fixture-only path receipt собраны в
`/private/tmp/polymeteo-transition-canary2-v1.json`:

- TP path: owner assignment, paper entry, executable open mark и TP25 after
  fees/depth — PROVEN;
- replacement path: тот же owner до/после, atomic old bid/new ask generation,
  replacement economics и official closeout — PROVEN;
- aggregate verdict: `CANARY2_FULL_ISOLATED_LIFECYCLE_PROVEN`;
- `economic_action=ISOLATED_PAPER_ONLY`;
- `activation_allowed=false`.

Open mark, realized paper TP, replacement result и official hold result не
смешиваются.

### Outcome minimum

Fresh read-only Server68 snapshot:

- paired scored: `193`;
- probability outputs: `386`;
- labelled transitions: `81`;
- independent station-days: `21`;
- waiting official outcomes: `111`.

Минимум 20 independent closes достигнут. Это доказывает только объём
предварительной оценки, не прибыльность.

## PARTIAL

Естественная Canary 1 после нового local fee cutoff ещё не появилась с полной
explicit heating receipt. Поэтому production-like path остаётся PARTIAL.

## NO_EVIDENCE

- Value thresholds и правило экономического допуска не определены.
- Нет отдельной trading activation boundary.
- Нет natural forward Canary 2 на действующей системе; доказана только
  изолированная механика.
- Нет разрешения считать текущую P(next) прибыльной торговой моделью.

## Tests

- Targeted: `53 passed`.
- Full: `5944 passed, 29 skipped, 10 warnings, 180 subtests passed in 54.13s`.
- Negative tests: fee contract cannot backfill old book; mismatched replacement
  generation is rejected; duplicate station-day cannot prove two independent
  paths; fixture cannot become runtime position.

## Current readiness

Fresh readiness result:

```text
BLOCKED
blocking_gates = [canary1, value_policy_frozen]
activation_allowed_by_this_report = false
```

## Safety

- Runtime/server files were not changed.
- No service was restarted.
- No trading activation boundary was created.
- Existing positions, owner, cohort and PnL were not rewritten.
- Live trading, real orders, risk and Telegram remain disabled.

## Verdict

`PARTIAL`

Explicit heating/fee recording contracts and isolated Canary 2 mechanics are
implemented and tested. Natural forward Canary 1 and value-policy boundary are
still intentionally blocked.
