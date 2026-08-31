# Transition Trading V2 — Outcome Label Adapter Dale Proof

## Что изменено

Добавлен строгий post-decision adapter:

- `core/transition_outcome_labels_v2.py`;
- `work/build_transition_outcome_labels_v2.py`;
- regression tests `tests/test_transition_outcome_labels_v2.py`.

Weather label определяется только как `NEXT_REACHED YES/NO`. Официальный
финальный максимум сравнивается с нижней границей exact-next interval в °C.
Цена рынка, settlement payout и PnL не используются как weather label.

## Archive replay

- bundles: **4043**;
- causal frozen rows: **3671**;
- labelled: **3591**;
- `NEXT_REACHED=YES`: **3021**;
- `NEXT_REACHED=NO`: **570**;
- label rejected: **80** — официальный closeout ещё не PROVEN;
- adapter rejected: **372** — 184 atomic validation failures и 188 reached,
  superseded до atomic book.

Все 3591 dataset IDs уникальны. Все 3591 label clocks строго позже decision.
Ни один неподтверждённый closeout не был заменён default или догадкой.

## C/F repair during proof

Первый диагностический replay выявил недопустимое сравнение official Fahrenheit
maximum с Celsius exact-next interval. Этот replay исключён из доказательства.
Adapter исправлен: используется `official_daily_max_c` против
`bucket_interval_c`. Добавлен отдельный Fahrenheit regression test.

Финальный результат по единицам:

- Celsius: YES 1826, NO 393;
- Fahrenheit: YES 1195, NO 177.

## Dale Proof

### PROVEN

- station/date/unit/settlement identity проверяются явно;
- label известна позже decision во всех 3591 строках;
- frozen feature snapshot не дополняется поздней историей;
- duplicates отсутствуют;
- MPMG historical rows не восстановлены;
- superseded rows не возвращены;
- market price и PnL не используются как weather truth.

### PARTIAL

- 80 frozen rows ждут доказанного official closeout;
- MPMG ждёт новые естественные forward bundles;
- city passport/history feature coverage ещё не завершено.

### NO_EVIDENCE / UNPROVEN

- готовность calibrated `P(next)` к economic gating;
- прибыльность новой модели.

### CONTRADICTED

- утверждение, что dataset уже полностью готов к обучению: historical
  plateau/reheat/reversal context пока отсутствует системно.

## Safety

`paper_only=true`, `shadow_only=true`, `decision_influence=false`. Runtime,
entries, bucket selection, sizing, TP, owner, PnL, live orders, risk и Telegram
не менялись. Activation boundary не создавалась.

## Verdict

`OUTCOME_LABEL_ADAPTER_PROVEN`; переход к обучению `P(next)` пока запрещён до
отдельного решения по historical context и train/validation cutoff.
