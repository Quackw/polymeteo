# Transition Trading V2 — Shadow Model Registry Dale Proof (2026-08-21)

claim: зарегистрировать `FULL control` + `SIMPLIFIED shadow` + causal
calibration, зафиксировать activation boundary, доказать нулевое влияние на
торговлю и продолжить MASTER SPEC со следующего незакрытого пункта.

verified scope: локальный dirty worktree
`codex/missed-ledger-projection-v1@a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`
и read-only проверка Server68 `68.183.9.4:/opt/weather-hunt/new-chat` в
`2026-08-21T10:14Z`.

verdict: **PROVEN** для регистрации, причинной calibration procedure,
локальной целостности и нулевого торгового влияния. Обязательный full-suite
gate MASTER SPEC закрыт. Forward-качество новой calibration остаётся
**UNPROVEN** до естественных случаев после boundary и не входит в утверждение
о технической готовности.

## Atomic claims

- `FULL_CONTROL` зарегистрирован — **PROVEN** —
  `transition_pnext_full_control_v1`, 21 frozen features, 3 134 causal training
  rows.
- `SIMPLIFIED_SHADOW` зарегистрирован отдельно — **PROVEN** —
  `transition_pnext_simplified_shadow_v1`, 7 заранее перечисленных features,
  отдельная model identity.
- Calibration причинная — **PROVEN** для способа обучения — обе Platt
  calibration обучены на 2 743 expanding date-ordered OOF predictions; поздний
  label не попадает в обучение более раннего fold.
- Calibration пригодна для будущих решений — **UNPROVEN** — статус артефакта
  намеренно `CAUSAL_OOF_FITTED_FORWARD_UNVALIDATED`.
- Shadow activation boundary зафиксирована — **PROVEN** —
  `2026-08-21T10:09:42Z`; `training_cutoff == boundary`; строки с
  `decision_at <= boundary` отклоняются.
- Нулевое влияние на торговлю локально — **PROVEN** — registry validator
  требует false для decision influence, economic activation, entry, owner,
  bucket, sizing, TP, live, orders, risk и Telegram; mutation tests проверяют
  каждое разрешение.
- Действующий V2 economic contract не изменён — **PROVEN** — при всех upstream
  gate=`PASS` он возвращает `OBSERVATION_ONLY / OWNER_V2_NOT_ACTIVATED`.
- Нулевое влияние на Server68 — **PROVEN** на момент read-only проверки —
  registry и probability module отсутствуют на runtime; deployment/copy/restart
  не выполнялись.
- MASTER SPEC продолжен — **PROVEN** в локальном scope — добавлен versioned
  shadow `P(next)` output и immutable non-economic Weather Decision Object.
- Full repository suite зелёный — **PROVEN** для текущего worktree —
  `5875 passed, 29 skipped, 180 subtests passed`. До ремонта было
  `5750 passed, 125 failed`: пять локально отсутствующих контрактов и
  рассинхронизированные manifest identities восстановлены без ослабления
  validator или торговых правил.

## Primary signal

Actual registry validation:

```text
roles=[FULL_CONTROL, SIMPLIFIED_SHADOW]
boundary=2026-08-21T10:09:42Z
runtime_consumers=0
decision_influence=false
economic_activation=false
paper_entry_allowed=false
owner_creation_allowed=false
bucket_selection_allowed=false
sizing_allowed=false
tp_allowed=false
```

Registry SHA-256:
`9bab7445d2575b717a5083b4b3cdf458fcd719964e779590b95c010cf02d63d4`.

Server68:

```text
runtime=/opt/weather-hunt/new-chat
registry_present=no
probability_present=no
```

## Supporting evidence

- `config/transition_trading_v2_shadow_model_registry_v1.json`;
- `core/transition_shadow_model_registry_v1.py`;
- `core/transition_pnext_feature_vector_v1.py`;
- `core/transition_shadow_probability_v1.py`;
- `core/transition_weather_decision_v2.py`;
- targeted tests include unsafe permission mutation, pre-boundary rejection,
  future feature rejection, causal-row mismatch, exact-next substitution and
  heating/source rejection.

## Contradictions

None for the scoped claim. Server68 still has an existing failed
`polymeteo-deadman-68.service` and several existing activating shadow services;
this means overall runtime health is not globally green, but the new registry
is absent there and cannot be their cause.

## Checks not passed

- No natural post-boundary probability row yet.
- No forward comparison FULL vs SIMPLIFIED yet.
- Calibration has not been validated on data unseen by its registration work.
- No server deployment or runtime canary was attempted, by design.
- Server68 не синхронизировался с локальным Transition package и не
  перезапускался. Read-only audit показал отдельную runtime-generation drift;
  это не было скрыто обновлением серверных manifest.

## Coverage boundary

Proof covers the local registry/contracts and absence from Server68 at the
observed time. It does not claim profitability, executable entry, economic
activation, or long-term runtime health.

## Reproduction

```bash
/Users/mac/miniforge3/bin/python3 -B -m pytest -q \
  tests/test_transition_shadow_model_registry_v1.py \
  tests/test_transition_shadow_probability_v1.py \
  tests/test_transition_weather_decision_v2.py \
  tests/test_transition_trading_v2_contract.py

PYTHONDONTWRITEBYTECODE=1 /Users/mac/miniforge3/bin/python3 -B -m pytest \
  -q -p no:cacheprovider
```

## Next decisive check

Первый естественный reached-row после `2026-08-21T10:09:42Z` должен создать
два comparable shadow probability outputs на одном frozen snapshot. До этого
не менять признаки, calibration, bucket, sizing, owner или TP.
